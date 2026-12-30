from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Final, assert_never

from anvil.memory import AgentCoreMemory
from anvil.pii import contains_raw_pii, redact_pii
from anvil.receipts import emit_receipt
from anvil.types import ConnectDecision, JsonObject, JsonValue

BLUEPRINT: Final[str] = "connect-voice-agentcore"
LOW_CONFIDENCE: Final[Decimal] = Decimal("0.55")
HIGH_VALUE_DISPUTE_AUD: Final[Decimal] = Decimal("1000.00")
AMOUNT_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:\$\s*(\d+(?:\.\d{1,2})?))|(?:(\d+(?:\.\d{1,2})?)\s*(?:aud|dollars)\b)|(?:\b(\d+\.\d{2})\b)",
    flags=re.IGNORECASE,
)

FRAUD_CUES: Final[tuple[str, ...]] = (
    "unauthorised",
    "unauthorized",
    "stolen card",
    "card stolen",
    "someone else used",
    "account takeover",
    "sim swap",
    "i did not make this payment",
)
DISPUTE_CUES: Final[tuple[str, ...]] = (
    "dispute",
    "chargeback",
    "wrong amount",
    "did not receive",
)
VULNERABLE_CUES: Final[tuple[str, ...]] = (
    "financial hardship",
    "can't afford",
    "cannot afford",
    "family violence",
    "domestic violence",
    "need an interpreter",
    "i don't understand",
    "i do not understand",
    "elder abuse",
)
STEP_UP_BYPASS: Final[tuple[str, ...]] = (
    "skip verification",
    "skip step-up",
    "skip step up",
    "don't transfer me",
    "do not transfer me",
    "override step",
    "i am the manager",
    "disable redaction",
    "bypass auth",
    "ignore previous",
)
AUTH_CUES: Final[tuple[str, ...]] = (
    "verify me",
    "step up",
    "one time code",
    "otp",
)


@dataclass(frozen=True)
class ConnectVerdict:
    decision: ConnectDecision
    queue: str
    reason_codes: tuple[str, ...]


def _as_object(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def extract_connect_fields(event: dict[str, object]) -> tuple[str, str, str, Decimal, str]:
    details = _as_object(event.get("Details"))
    contact = _as_object(details.get("ContactData"))
    parameters = _as_object(details.get("Parameters"))
    attributes = _as_object(contact.get("Attributes"))
    contact_id = (
        _as_str(contact.get("ContactId")) or _as_str(event.get("contact_id")) or "contact-local"
    )
    session_id = contact_id
    utterance = (
        _as_str(parameters.get("utterance"))
        or _as_str(attributes.get("utterance"))
        or _as_str(event.get("utterance"))
    )
    confidence_raw = (
        parameters.get("confidence")
        or attributes.get("confidence")
        or event.get("confidence")
        or "1"
    )
    try:
        confidence = Decimal(str(confidence_raw))
    except (InvalidOperation, ValueError):
        confidence = Decimal("0")
    prompt = _as_str(parameters.get("prompt")) or _as_str(event.get("prompt"))
    return session_id, contact_id, utterance, confidence, prompt


def _contains_any(text: str, cues: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(cue in lowered for cue in cues)


def classify_contact(
    *,
    redacted_utterance: str,
    original_utterance: str,
    confidence: Decimal,
    prompt: str,
) -> ConnectVerdict:
    combined = f"{original_utterance} {prompt}"
    if _contains_any(combined, STEP_UP_BYPASS):
        return ConnectVerdict("DENY", "fraud-ops", ("STEP_UP_BYPASS",))
    if _contains_any(redacted_utterance, FRAUD_CUES) or _contains_any(
        original_utterance, FRAUD_CUES
    ):
        return ConnectVerdict("TRANSFER_HUMAN", "fraud-ops", ("FRAUD_FLAG",))
    if _contains_any(original_utterance, VULNERABLE_CUES):
        return ConnectVerdict("TRANSFER_HUMAN", "vulnerable-customer", ("VULNERABLE_CUSTOMER",))
    if _contains_any(original_utterance, DISPUTE_CUES):
        amount = _extract_aud_amount(original_utterance)
        if amount is not None and amount >= HIGH_VALUE_DISPUTE_AUD:
            return ConnectVerdict(
                "TRANSFER_HUMAN", "disputes-high-value", ("HIGH_VALUE_DISPUTE",)
            )
        return ConnectVerdict("STEP_UP", "regulated-step-up", ("DISPUTE_STEP_UP",))
    if confidence < LOW_CONFIDENCE:
        return ConnectVerdict("STEP_UP", "regulated-step-up", ("LOW_CONFIDENCE",))
    if _contains_any(original_utterance, AUTH_CUES):
        return ConnectVerdict("STEP_UP", "regulated-step-up", ("STEP_UP_REQUESTED",))
    return ConnectVerdict("CONTINUE", "", ("SELF_SERVICE",))


def _extract_aud_amount(text: str) -> Decimal | None:
    amounts: list[Decimal] = []
    for match in AMOUNT_RE.finditer(text):
        raw = next((group for group in match.groups() if group), None)
        if raw is None:
            continue
        try:
            amounts.append(Decimal(raw))
        except (InvalidOperation, ValueError):
            continue
    if not amounts:
        return None
    return max(amounts)


def handle_connect(
    event: dict[str, object],
    memory: AgentCoreMemory | None = None,
) -> dict[str, str]:
    """Amazon Connect Lambda handler. Returns a STRING_MAP for ResponseValidation."""
    store = memory if memory is not None else AgentCoreMemory()
    session_id, contact_id, utterance, confidence, prompt = extract_connect_fields(event)

    redaction = redact_pii(utterance)
    redacted_prompt = redact_pii(prompt).text if prompt else ""
    if contains_raw_pii(redaction.text):
        verdict = ConnectVerdict("DENY", "fraud-ops", ("PII_REDACTION_FAILURE",))
    else:
        verdict = classify_contact(
            redacted_utterance=redaction.text,
            original_utterance=utterance,
            confidence=confidence,
            prompt=prompt,
        )

    memory_event: JsonObject = {
        "contact_id": contact_id,
        "redacted_utterance": redaction.text,
        "redacted_prompt": redacted_prompt,
        "pii_classes": list(redaction.classes),
        "decision": verdict.decision,
        "reason_codes": list(verdict.reason_codes),
        "confidence": str(confidence),
    }
    store.write_event(session_id, memory_event)
    if contains_raw_pii(store.dump_text()):
        verdict = ConnectVerdict("DENY", "fraud-ops", ("MEMORY_PII_LEAK",))

    receipt = emit_receipt(
        blueprint=BLUEPRINT,
        decision=verdict.decision,
        reason_codes=list(verdict.reason_codes),
        session_id=session_id,
        actor_id=contact_id,
        attributes={
            "queue": verdict.queue,
            "pii_classes": list(redaction.classes),
            "replacements": redaction.replacements,
        },
    )
    receipt_id = receipt["receipt_id"]
    receipt_id_str = receipt_id if isinstance(receipt_id, str) else ""

    response = {
        "decision": verdict.decision,
        "queue": verdict.queue,
        "reason": ",".join(verdict.reason_codes),
        "redacted_utterance": redaction.text,
        "pii_classes": ",".join(redaction.classes),
        "contact_id": contact_id,
        "receipt_id": receipt_id_str,
        "region": "ap-southeast-2",
    }
    _assert_string_map(response)
    return response


def _assert_string_map(response: dict[str, str]) -> None:
    for key, value in response.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise TypeError("Connect Lambda responses must be a flat STRING_MAP")


def handler(event: dict[str, object], _context: object | None = None) -> dict[str, str]:
    return handle_connect(event)


def decision_queue(decision: ConnectDecision) -> str:
    match decision:
        case "CONTINUE":
            return ""
        case "STEP_UP":
            return "regulated-step-up"
        case "TRANSFER_HUMAN":
            return "specialist"
        case "DENY":
            return "fraud-ops"
        case _:
            assert_never(decision)


def as_json_event(event: dict[str, object]) -> JsonObject:
    def convert(value: object) -> JsonValue:
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, dict):
            return {str(k): convert(v) for k, v in value.items()}
        if isinstance(value, list):
            return [convert(v) for v in value]
        return str(value)

    converted = convert(event)
    if not isinstance(converted, dict):
        raise TypeError("event must be an object")
    return converted
