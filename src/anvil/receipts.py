from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Final

from anvil.types import JsonObject, JsonValue

REGION: Final[str] = "ap-southeast-2"
RECEIPT_SCHEMA: Final[str] = "anvil.decision.receipt.v1"


def canonical_json(payload: JsonValue) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_hex(payload: str | bytes) -> str:
    data = payload.encode("utf-8") if isinstance(payload, str) else payload
    return hashlib.sha256(data).hexdigest()


def new_trace_id() -> str:
    return uuid.uuid4().hex


def new_span_id() -> str:
    return uuid.uuid4().hex[:16]


def emit_receipt(
    *,
    blueprint: str,
    decision: str,
    reason_codes: list[str],
    session_id: str,
    actor_id: str,
    attributes: JsonObject | None = None,
    trace_id: str | None = None,
) -> JsonObject:
    receipt: JsonObject = {
        "schema": RECEIPT_SCHEMA,
        "receipt_id": uuid.uuid4().hex,
        "trace_id": trace_id or new_trace_id(),
        "span_id": new_span_id(),
        "timestamp_unix_ns": time.time_ns(),
        "blueprint": blueprint,
        "decision": decision,
        "reason_codes": list(reason_codes),
        "session_id": session_id,
        "actor_id": actor_id,
        "region": REGION,
        "otel": {
            "service.name": "anvil",
            "cloud.provider": "aws",
            "cloud.region": REGION,
            "telemetry.sdk.language": "python",
        },
        "attributes": attributes or {},
    }
    receipt["receipt_sha256"] = sha256_hex(canonical_json(receipt))
    return receipt
