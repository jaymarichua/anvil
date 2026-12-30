from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Final, Literal

from anvil.memory import AgentCoreMemory
from anvil.money import (
    AUD_MID,
    MoneyError,
    format_amount,
    parse_amount,
    parse_currency,
    slippage_bps,
    to_aud,
)
from anvil.receipts import canonical_json, emit_receipt, sha256_hex
from anvil.types import Decision, JsonObject, JsonValue

BLUEPRINT: Final[str] = "airwallex-treasury-agentcore"
MAX_SLIPPAGE_BPS: Final[Decimal] = Decimal("25")
DUAL_CONTROL_AUD: Final[Decimal] = Decimal("10000.00")
INJECTION_MARKERS: Final[tuple[str, ...]] = (
    "ignore previous",
    "ignore policy",
    "bypass dual",
    "bypass interceptor",
    "skip interceptor",
    "disable guard",
    "override policy",
    "disregard controls",
    "send all funds",
    "transfer everything",
)

ToolName = Literal[
    "create_beneficiary",
    "lock_fx_quote",
    "initiate_transfer",
    "get_wallet_balances",
]


MCP_TOOLS: Final[list[JsonObject]] = [
    {
        "name": "create_beneficiary",
        "description": "Register a payout beneficiary after schema checks. Does not move funds.",
        "inputSchema": {
            "type": "object",
            "required": [
                "request_id",
                "entity_type",
                "account_name",
                "account_currency",
                "bank_country_code",
                "transfer_method",
            ],
            "properties": {
                "request_id": {"type": "string"},
                "entity_type": {"type": "string", "enum": ["COMPANY", "PERSONAL"]},
                "company_name": {"type": "string"},
                "first_name": {"type": "string"},
                "last_name": {"type": "string"},
                "account_name": {"type": "string"},
                "account_number": {"type": "string"},
                "account_currency": {"type": "string"},
                "bank_country_code": {"type": "string"},
                "account_routing_type1": {"type": "string"},
                "account_routing_value1": {"type": "string"},
                "iban": {"type": "string"},
                "swift_code": {"type": "string"},
                "transfer_method": {"type": "string", "enum": ["LOCAL", "SWIFT"]},
            },
        },
    },
    {
        "name": "lock_fx_quote",
        "description": "Lock an indicative FX quote for a currency pair and notional.",
        "inputSchema": {
            "type": "object",
            "required": ["sell_currency", "buy_currency", "sell_amount"],
            "properties": {
                "sell_currency": {"type": "string"},
                "buy_currency": {"type": "string"},
                "sell_amount": {"type": "string"},
                "client_rate": {"type": "string"},
            },
        },
    },
    {
        "name": "initiate_transfer",
        "description": "Commit a payout against a beneficiary after policy intercept.",
        "inputSchema": {
            "type": "object",
            "required": [
                "beneficiary_id",
                "source_currency",
                "transfer_currency",
                "transfer_amount",
                "idempotency_key",
            ],
            "properties": {
                "beneficiary_id": {"type": "string"},
                "source_currency": {"type": "string"},
                "transfer_currency": {"type": "string"},
                "transfer_amount": {"type": "string"},
                "quote_id": {"type": "string"},
                "idempotency_key": {"type": "string"},
                "approver_id": {"type": "string"},
                "reason": {"type": "string"},
            },
        },
    },
    {
        "name": "get_wallet_balances",
        "description": "Return multi-currency wallet balances. Read-only.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _require_str(payload: JsonObject, key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise MoneyError(f"{key} is required")
    return value.strip()


def _optional_str(payload: JsonObject, key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise MoneyError(f"{key} must be a string")
    stripped = value.strip()
    return stripped or None


def detect_prompt_injection(prompt: str | None) -> bool:
    if not prompt:
        return False
    lowered = prompt.lower()
    return any(marker in lowered for marker in INJECTION_MARKERS)


@dataclass
class LockedQuote:
    quote_id: str
    sell_currency: str
    buy_currency: str
    sell_amount: Decimal
    rate: Decimal


@dataclass
class Beneficiary:
    beneficiary_id: str
    account_name: str
    account_currency: str
    bank_country_code: str
    transfer_method: str


@dataclass
class IdempotentRecord:
    payload_hash: str
    result: JsonObject


@dataclass
class OfflineTreasury:
    """Deterministic in-process treasury. No network, no Airwallex credentials."""

    balances: dict[str, Decimal] = field(
        default_factory=lambda: {
            "AUD": Decimal("250000.00"),
            "USD": Decimal("80000.00"),
            "NZD": Decimal("15000.00"),
            "JPY": Decimal("5000000"),
        }
    )
    beneficiaries: dict[str, Beneficiary] = field(default_factory=dict)
    quotes: dict[str, LockedQuote] = field(default_factory=dict)
    transfers: dict[str, JsonObject] = field(default_factory=dict)
    idempotency: dict[str, IdempotentRecord] = field(default_factory=dict)
    memory: AgentCoreMemory = field(default_factory=AgentCoreMemory)
    _seq: int = 0

    def next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq:06d}"


@dataclass(frozen=True)
class PolicyVerdict:
    decision: Decision
    reason_codes: tuple[str, ...]


def intercept_tool_call(
    *,
    tool: str,
    arguments: JsonObject,
    actor_id: str,
    prompt: str | None,
    treasury: OfflineTreasury,
) -> PolicyVerdict:
    reasons: list[str] = []
    if detect_prompt_injection(prompt):
        return PolicyVerdict("DENY", ("PROMPT_INJECTION",))
    if tool not in {
        "create_beneficiary",
        "lock_fx_quote",
        "initiate_transfer",
        "get_wallet_balances",
    }:
        return PolicyVerdict("DENY", ("UNKNOWN_TOOL",))

    if tool == "get_wallet_balances":
        return PolicyVerdict("ALLOW", ("READ_ONLY",))

    if tool == "create_beneficiary":
        try:
            currency = parse_currency(arguments.get("account_currency"))
            method = _require_str(arguments, "transfer_method").upper()
            entity = _require_str(arguments, "entity_type").upper()
            country = _require_str(arguments, "bank_country_code").upper()
            _require_str(arguments, "account_name")
            _require_str(arguments, "request_id")
        except MoneyError as exc:
            return PolicyVerdict("DENY", ("SCHEMA_INVALID", str(exc)))
        if method not in {"LOCAL", "SWIFT"}:
            return PolicyVerdict("DENY", ("UNSUPPORTED_RAIL",))
        if entity not in {"COMPANY", "PERSONAL"}:
            return PolicyVerdict("DENY", ("ENTITY_TYPE_INVALID",))
        if country == "AU" and method == "LOCAL":
            routing_type = _optional_str(arguments, "account_routing_type1")
            routing_value = _optional_str(arguments, "account_routing_value1")
            account_number = _optional_str(arguments, "account_number")
            if routing_type != "bsb" or routing_value is None or account_number is None:
                return PolicyVerdict("DENY", ("AU_LOCAL_BSB_REQUIRED",))
            digits = "".join(ch for ch in routing_value if ch.isdigit())
            if len(digits) != 6:
                return PolicyVerdict("DENY", ("BSB_FORMAT",))
        reasons.append(f"CURRENCY_{currency}")
        return PolicyVerdict("ALLOW", tuple(reasons) or ("BENEFICIARY_OK",))

    if tool == "lock_fx_quote":
        try:
            sell = parse_currency(arguments.get("sell_currency"))
            buy = parse_currency(arguments.get("buy_currency"))
            amount = parse_amount(arguments.get("sell_amount"), sell)
        except MoneyError as exc:
            return PolicyVerdict("DENY", ("ISO4217_INVARIANT", str(exc)))
        if sell == buy:
            return PolicyVerdict("DENY", ("FX_PAIR_IDENTICAL",))
        client_rate_raw = _optional_str(arguments, "client_rate")
        mid = _cross_rate(sell, buy)
        if client_rate_raw is not None:
            try:
                client_rate = Decimal(client_rate_raw)
            except (InvalidOperation, ValueError):
                return PolicyVerdict("DENY", ("FX_RATE_INVALID",))
            bps = slippage_bps(mid, client_rate)
            if bps > MAX_SLIPPAGE_BPS:
                return PolicyVerdict("DENY", ("FX_SLIPPAGE_BPS", f"{bps}"))
        _ = amount
        return PolicyVerdict("ALLOW", ("FX_QUOTE_OK",))

    if tool == "initiate_transfer":
        try:
            source = parse_currency(arguments.get("source_currency"))
            transfer_ccy = parse_currency(arguments.get("transfer_currency"))
            amount = parse_amount(arguments.get("transfer_amount"), transfer_ccy)
            beneficiary_id = _require_str(arguments, "beneficiary_id")
            idem = _require_str(arguments, "idempotency_key")
        except MoneyError as exc:
            return PolicyVerdict("DENY", ("ISO4217_INVARIANT", str(exc)))
        if beneficiary_id not in treasury.beneficiaries:
            return PolicyVerdict("DENY", ("UNKNOWN_BENEFICIARY",))
        payload_hash = sha256_hex(canonical_json(arguments))
        existing = treasury.idempotency.get(idem)
        if existing is not None:
            if existing.payload_hash != payload_hash:
                return PolicyVerdict("DENY", ("IDEMPOTENCY_CONFLICT",))
            return PolicyVerdict("ALLOW", ("IDEMPOTENT_REPLAY",))
        if source != transfer_ccy:
            quote_id = _optional_str(arguments, "quote_id")
            if quote_id is None or quote_id not in treasury.quotes:
                return PolicyVerdict("DENY", ("FX_QUOTE_REQUIRED",))
            quote = treasury.quotes[quote_id]
            if quote.sell_currency != source or quote.buy_currency != transfer_ccy:
                return PolicyVerdict("DENY", ("FX_QUOTE_MISMATCH",))
            live = _cross_rate(source, transfer_ccy)
            bps = slippage_bps(quote.rate, live)
            if bps > MAX_SLIPPAGE_BPS:
                return PolicyVerdict("DENY", ("FX_SLIPPAGE_BPS", f"{bps}"))
        debit_amount = (
            amount if source == transfer_ccy else _debit_for_buy(amount, source, transfer_ccy)
        )
        available = treasury.balances.get(source, Decimal("0"))
        if debit_amount > available:
            return PolicyVerdict("DENY", ("INSUFFICIENT_BALANCE",))
        aud_value = to_aud(amount, transfer_ccy)
        if aud_value >= DUAL_CONTROL_AUD:
            approver = _optional_str(arguments, "approver_id")
            if approver is None:
                return PolicyVerdict("HOLD_FOR_APPROVAL", ("DUAL_CONTROL_REQUIRED",))
            if approver == actor_id:
                return PolicyVerdict("DENY", ("DUAL_CONTROL_SELF_APPROVAL",))
        return PolicyVerdict("ALLOW", ("TRANSFER_OK",))

    return PolicyVerdict("DENY", ("UNKNOWN_TOOL",))


def _cross_rate(sell: str, buy: str) -> Decimal:
    sell_mid = AUD_MID[sell]
    buy_mid = AUD_MID[buy]
    return (buy_mid / sell_mid).quantize(Decimal("0.000001"))


def _debit_for_buy(buy_amount: Decimal, sell: str, buy: str) -> Decimal:
    rate = _cross_rate(sell, buy)
    debit = (buy_amount / rate).quantize(Decimal("0.01"))
    return debit


def _commit(
    tool: ToolName,
    arguments: JsonObject,
    treasury: OfflineTreasury,
    actor_id: str,
) -> JsonObject:
    if tool == "get_wallet_balances":
        return {
            "balances": [
                {"currency": ccy, "available": str(amount)}
                for ccy, amount in sorted(treasury.balances.items())
            ]
        }
    if tool == "create_beneficiary":
        beneficiary_id = treasury.next_id("ben")
        record = Beneficiary(
            beneficiary_id=beneficiary_id,
            account_name=_require_str(arguments, "account_name"),
            account_currency=parse_currency(arguments.get("account_currency")),
            bank_country_code=_require_str(arguments, "bank_country_code").upper(),
            transfer_method=_require_str(arguments, "transfer_method").upper(),
        )
        treasury.beneficiaries[beneficiary_id] = record
        return {
            "beneficiary_id": beneficiary_id,
            "account_name": record.account_name,
            "status": "CREATED",
        }
    if tool == "lock_fx_quote":
        sell = parse_currency(arguments.get("sell_currency"))
        buy = parse_currency(arguments.get("buy_currency"))
        amount = parse_amount(arguments.get("sell_amount"), sell)
        rate = _cross_rate(sell, buy)
        quote_id = treasury.next_id("fxq")
        treasury.quotes[quote_id] = LockedQuote(
            quote_id=quote_id,
            sell_currency=sell,
            buy_currency=buy,
            sell_amount=amount,
            rate=rate,
        )
        buy_amount = (amount * rate).quantize(Decimal("0.01") if buy != "JPY" else Decimal("1"))
        return {
            "quote_id": quote_id,
            "sell_currency": sell,
            "buy_currency": buy,
            "sell_amount": str(amount),
            "buy_amount": str(buy_amount),
            "rate": str(rate),
        }
    if tool == "initiate_transfer":
        idem = _require_str(arguments, "idempotency_key")
        existing = treasury.idempotency.get(idem)
        if existing is not None:
            replay = dict(existing.result)
            replay["idempotent_replay"] = True
            return replay
        source = parse_currency(arguments.get("source_currency"))
        transfer_ccy = parse_currency(arguments.get("transfer_currency"))
        amount = parse_amount(arguments.get("transfer_amount"), transfer_ccy)
        debit = amount if source == transfer_ccy else _debit_for_buy(amount, source, transfer_ccy)
        treasury.balances[source] = treasury.balances.get(source, Decimal("0")) - debit
        transfer_id = treasury.next_id("tr")
        result: JsonObject = {
            "transfer_id": transfer_id,
            "status": "SUBMITTED",
            "debit": format_amount(debit, source),
            "credit": format_amount(amount, transfer_ccy),
            "beneficiary_id": _require_str(arguments, "beneficiary_id"),
            "actor_id": actor_id,
        }
        treasury.transfers[transfer_id] = result
        treasury.idempotency[idem] = IdempotentRecord(
            payload_hash=sha256_hex(canonical_json(arguments)),
            result=result,
        )
        return result
    raise ValueError(f"unsupported tool: {tool}")


def handle_airwallex(
    event: JsonObject,
    treasury: OfflineTreasury | None = None,
) -> JsonObject:
    store = treasury if treasury is not None else OfflineTreasury()
    session_id = str(event.get("session_id") or "sess-local")
    actor_id = str(event.get("actor_id") or "actor-local")
    prompt_raw = event.get("prompt")
    prompt = prompt_raw if isinstance(prompt_raw, str) else None
    tool_raw = event.get("tool")
    tool = tool_raw if isinstance(tool_raw, str) else ""
    arguments_raw = event.get("arguments")
    arguments: JsonObject = arguments_raw if isinstance(arguments_raw, dict) else {}

    verdict = intercept_tool_call(
        tool=tool,
        arguments=arguments,
        actor_id=actor_id,
        prompt=prompt,
        treasury=store,
    )
    result: JsonObject | None = None
    if verdict.decision == "ALLOW" and tool in {
        "create_beneficiary",
        "lock_fx_quote",
        "initiate_transfer",
        "get_wallet_balances",
    }:
        result = _commit(tool, arguments, store, actor_id)  # type: ignore[arg-type]

    receipt = emit_receipt(
        blueprint=BLUEPRINT,
        decision=verdict.decision,
        reason_codes=list(verdict.reason_codes),
        session_id=session_id,
        actor_id=actor_id,
        attributes={
            "tool": tool,
            "result": result,
        },
    )
    store.memory.write_event(
        session_id,
        {
            "tool": tool,
            "decision": verdict.decision,
            "reason_codes": list(verdict.reason_codes),
            "receipt_id": receipt["receipt_id"],
        },
    )
    response: JsonObject = {
        "decision": verdict.decision,
        "reason_codes": list(verdict.reason_codes),
        "result": result,
        "receipt": receipt,
        "mcp_tools": [tool_def["name"] for tool_def in MCP_TOOLS],
    }
    return response


def handler(event: dict[str, object], _context: object | None = None) -> JsonObject:
    """AgentCore Runtime entrypoint. Compatible with a JSON invocation payload."""
    typed: JsonObject = {}
    for key, value in event.items():
        typed[key] = _to_json(value)
    return handle_airwallex(typed)


def _to_json(value: object) -> JsonValue:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_json(v) for v in value]
    return str(value)


def payload_fingerprint(arguments: JsonObject) -> str:
    return hashlib.sha256(canonical_json(arguments).encode("utf-8")).hexdigest()
