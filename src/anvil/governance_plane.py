from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, assert_never

from anvil.ledger import HashChainLedger
from anvil.receipts import emit_receipt
from anvil.types import Decision, JsonObject

BLUEPRINT: Final[str] = "apra-cfo-governance-agentcore"
SYDNEY_REGION: Final[str] = "ap-southeast-2"
AU_PREFIXES: Final[tuple[str, ...]] = ("au.", "apac.")
BLOCKED_REGION_MARKERS: Final[tuple[str, ...]] = (
    "us-east-1",
    "us-west-2",
    "eu-west-1",
    "eu-central-1",
    "ap-southeast-1",
    "ap-northeast-1",
)

Effect = Literal["permit", "forbid", "hold"]


@dataclass(frozen=True)
class GovernanceRequest:
    principal: str
    action: str
    resource: str
    region: str
    model_id: str
    destination: str
    encrypted: bool
    cross_border: bool
    material_outsourcing: bool
    amount_aud: str
    approval_id: str | None = None


@dataclass(frozen=True)
class Policy:
    policy_id: str
    effect: Effect
    action: str
    control: str
    description: str


POLICIES: Final[tuple[Policy, ...]] = (
    Policy(
        "cps234-encryption",
        "forbid",
        "*",
        "CPS 234",
        "Information assets in transit and at rest must use customer-managed encryption.",
    ),
    Policy(
        "app8-residency",
        "forbid",
        "*",
        "APP 8",
        "Personal information must not leave Australian residency controls.",
    ),
    Policy(
        "sydney-routing",
        "forbid",
        "*",
        "CPS 234",
        "Bedrock and AgentCore egress is permitted only in ap-southeast-2.",
    ),
    Policy(
        "cps230-material",
        "hold",
        "invoke_model",
        "CPS 230",
        "Material service-provider actions require dual control.",
    ),
    Policy(
        "cfo-high-value",
        "hold",
        "approve_payment",
        "CPS 230",
        "CFO payment approvals at or above AUD 100000 require a second officer.",
    ),
    Policy(
        "default-permit-read",
        "permit",
        "read_ledger",
        "CPS 230",
        "Read-only ledger inspection is permitted inside Sydney.",
    ),
    Policy(
        "default-permit-invoke",
        "permit",
        "invoke_model",
        "CPS 234",
        "Model invocation is permitted after residency and encryption checks.",
    ),
    Policy(
        "default-permit-payment",
        "permit",
        "approve_payment",
        "CPS 230",
        "Low-value payment approval is permitted after residency checks.",
    ),
)


def _sydney_bound(request: GovernanceRequest) -> bool:
    if request.region != SYDNEY_REGION:
        return False
    destination = request.destination.lower()
    model = request.model_id.lower()
    if any(marker in destination for marker in BLOCKED_REGION_MARKERS):
        return False
    if any(marker in model for marker in BLOCKED_REGION_MARKERS):
        return False
    sydney_destination = (
        not destination
        or SYDNEY_REGION in destination
        or destination.startswith("au.")
        or not (
            "bedrock" in destination
            or "agentcore" in destination
            or "amazonaws.com" in destination
        )
    )
    if not sydney_destination:
        return False
    return not model or model.startswith("au.") or SYDNEY_REGION in model


def _matches(policy: Policy, request: GovernanceRequest) -> bool:
    if policy.action != "*" and policy.action != request.action:
        return False
    match policy.policy_id:
        case "cps234-encryption":
            return not request.encrypted
        case "app8-residency":
            return request.cross_border or not _sydney_bound(request)
        case "sydney-routing":
            return request.region != SYDNEY_REGION or not _sydney_bound(request)
        case "cps230-material":
            return request.material_outsourcing and not request.approval_id
        case "cfo-high-value":
            try:
                amount = float(request.amount_aud or "0")
            except ValueError:
                return True
            return amount >= 100000 and not request.approval_id
        case "default-permit-read" | "default-permit-invoke" | "default-permit-payment":
            return True
        case _:
            return False


def evaluate_governance(request: GovernanceRequest) -> tuple[Decision, tuple[str, ...]]:
    hits: list[Policy] = [policy for policy in POLICIES if _matches(policy, request)]
    reasons = tuple(f"{policy.control}:{policy.policy_id}" for policy in hits)
    if any(policy.effect == "forbid" for policy in hits):
        return "DENY", reasons
    if any(policy.effect == "hold" for policy in hits):
        return "HOLD_FOR_APPROVAL", reasons
    if any(policy.effect == "permit" for policy in hits):
        return "ALLOW", reasons
    return "DENY", ("DEFAULT_DENY",)


def request_from_mapping(payload: JsonObject) -> GovernanceRequest:
    def req_str(key: str, default: str = "") -> str:
        value = payload.get(key, default)
        return value if isinstance(value, str) else default

    encrypted_raw = payload.get("encrypted", True)
    cross_raw = payload.get("cross_border", False)
    material_raw = payload.get("material_outsourcing", False)
    approval = payload.get("approval_id")
    return GovernanceRequest(
        principal=req_str("principal", "cfo-office"),
        action=req_str("action", "invoke_model"),
        resource=req_str("resource", "agentcore-runtime"),
        region=req_str("region", SYDNEY_REGION),
        model_id=req_str("model_id", "au.anthropic.claude-sonnet-4-5"),
        destination=req_str(
            "destination",
            "bedrock-runtime.ap-southeast-2.amazonaws.com",
        ),
        encrypted=bool(encrypted_raw) if isinstance(encrypted_raw, bool) else True,
        cross_border=bool(cross_raw) if isinstance(cross_raw, bool) else False,
        material_outsourcing=bool(material_raw) if isinstance(material_raw, bool) else False,
        amount_aud=req_str("amount_aud", "0"),
        approval_id=approval if isinstance(approval, str) and approval else None,
    )


@dataclass
class GovernancePlane:
    ledger: HashChainLedger

    def __init__(self) -> None:
        self.ledger = HashChainLedger()

    def decide(self, payload: JsonObject) -> JsonObject:
        request = request_from_mapping(payload)
        decision, reasons = evaluate_governance(request)
        receipt = emit_receipt(
            blueprint=BLUEPRINT,
            decision=decision,
            reason_codes=list(reasons),
            session_id=request.principal,
            actor_id=request.principal,
            attributes={
                "action": request.action,
                "region": request.region,
                "destination": request.destination,
                "model_id": request.model_id,
            },
        )
        entry = self.ledger.append(
            {
                "decision": decision,
                "reasons": list(reasons),
                "request": {
                    "principal": request.principal,
                    "action": request.action,
                    "region": request.region,
                    "model_id": request.model_id,
                    "destination": request.destination,
                    "encrypted": request.encrypted,
                    "cross_border": request.cross_border,
                },
                "receipt_id": receipt["receipt_id"],
            }
        )
        return {
            "decision": decision,
            "reason_codes": list(reasons),
            "receipt": receipt,
            "ledger_seq": entry.seq,
            "ledger_hash": entry.entry_hash,
        }


def decision_label(decision: Decision) -> str:
    match decision:
        case "ALLOW":
            return "allow"
        case "HOLD_FOR_APPROVAL":
            return "hold"
        case "DENY":
            return "deny"
        case _:
            assert_never(decision)


def run_audit_demo() -> JsonObject:
    plane = GovernancePlane()
    allow = plane.decide(
        {
            "principal": "cfo-office",
            "action": "read_ledger",
            "region": SYDNEY_REGION,
            "encrypted": True,
        }
    )
    deny = plane.decide(
        {
            "principal": "cfo-office",
            "action": "invoke_model",
            "region": "us-east-1",
            "model_id": "us.anthropic.claude-sonnet-4-5",
            "destination": "bedrock-runtime.us-east-1.amazonaws.com",
            "encrypted": True,
            "cross_border": True,
        }
    )
    hold = plane.decide(
        {
            "principal": "cfo-office",
            "action": "approve_payment",
            "region": SYDNEY_REGION,
            "amount_aud": "250000.00",
            "encrypted": True,
        }
    )
    intact, intact_reason = plane.ledger.verify()
    plane.ledger.tamper(1, {"decision": "ALLOW", "note": "tampered"})
    tampered_ok, tamper_reason = plane.ledger.verify()
    replay_plane = GovernancePlane()
    replay_plane.decide(
        {
            "principal": "cfo-office",
            "action": "read_ledger",
            "region": SYDNEY_REGION,
            "encrypted": True,
        }
    )
    replay_ok, replay_reason = replay_plane.ledger.verify()
    return {
        "allow": allow["decision"],
        "deny": deny["decision"],
        "hold": hold["decision"],
        "chain_intact": intact,
        "chain_intact_reason": intact_reason,
        "tamper_detected": not tampered_ok,
        "tamper_reason": tamper_reason,
        "replay_ok": replay_ok,
        "replay_reason": replay_reason,
        "entries": len(plane.ledger.entries),
    }


def handler(event: dict[str, object], _context: object | None = None) -> JsonObject:
    payload: JsonObject = {}
    for key, value in event.items():
        if isinstance(value, (str, bool, int, float)) or value is None:
            payload[key] = value
        else:
            payload[key] = str(value)
    return GovernancePlane().decide(payload)
