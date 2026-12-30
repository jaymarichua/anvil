from __future__ import annotations

from anvil.governance_plane import (
    GovernancePlane,
    evaluate_governance,
    request_from_mapping,
    run_audit_demo,
)
from anvil.ledger import HashChainLedger


def test_sydney_allow_and_cross_region_deny() -> None:
    allow, _ = evaluate_governance(
        request_from_mapping(
            {
                "action": "invoke_model",
                "region": "ap-southeast-2",
                "model_id": "au.anthropic.claude-sonnet-4-5",
                "destination": "bedrock-runtime.ap-southeast-2.amazonaws.com",
                "encrypted": True,
            }
        )
    )
    deny, reasons = evaluate_governance(
        request_from_mapping(
            {
                "action": "invoke_model",
                "region": "us-east-1",
                "model_id": "us.anthropic.claude-sonnet-4-5",
                "destination": "bedrock-runtime.us-east-1.amazonaws.com",
                "encrypted": True,
                "cross_border": True,
            }
        )
    )
    assert allow == "ALLOW"
    assert deny == "DENY"
    assert reasons


def test_hash_chain_detects_tamper() -> None:
    ledger = HashChainLedger()
    ledger.append({"decision": "ALLOW"})
    ledger.append({"decision": "DENY"})
    ok, _ = ledger.verify()
    assert ok
    ledger.tamper(2, {"decision": "ALLOW"})
    broken, reason = ledger.verify()
    assert not broken
    assert "mismatch" in reason


def test_audit_demo_replay_and_adversarial() -> None:
    report = run_audit_demo()
    assert report["chain_intact"] is True
    assert report["tamper_detected"] is True
    assert report["replay_ok"] is True
    assert report["deny"] == "DENY"


def test_high_value_cfo_payment_holds() -> None:
    plane = GovernancePlane()
    out = plane.decide(
        {
            "action": "approve_payment",
            "amount_aud": "100000.00",
            "region": "ap-southeast-2",
            "encrypted": True,
            "model_id": "au.anthropic.claude-sonnet-4-5",
            "destination": "bedrock-runtime.ap-southeast-2.amazonaws.com",
        }
    )
    assert out["decision"] == "HOLD_FOR_APPROVAL"
    intact, _ = plane.ledger.verify()
    assert intact
