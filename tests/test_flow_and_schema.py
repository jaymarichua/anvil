from __future__ import annotations

import json

from jsonschema import Draft202012Validator

from anvil.airwallex_agentcore import handle_airwallex
from tests.conftest import BLUEPRINTS, SCHEMAS


def test_connect_flow_schema_and_required_actions() -> None:
    flow_path = (
        BLUEPRINTS / "connect-voice-agentcore" / "flows" / "regulated-banking-agentcore-flow.json"
    )
    schema = json.loads((SCHEMAS / "connect-contact-flow.schema.json").read_text(encoding="utf-8"))
    flow = json.loads(flow_path.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(flow)
    identifiers = {action["Identifier"] for action in flow["Actions"]}
    assert flow["StartAction"] in identifiers
    types = {action["Type"] for action in flow["Actions"]}
    assert "InvokeLambdaFunction" in types
    assert "TransferContactToQueue" in types
    lambda_actions = [a for a in flow["Actions"] if a["Type"] == "InvokeLambdaFunction"]
    assert lambda_actions[0]["Parameters"]["ResponseValidation"]["ResponseType"] == "STRING_MAP"
    assert "ap-southeast-2" in lambda_actions[0]["Parameters"]["LambdaFunctionARN"]
    for action in flow["Actions"]:
        nxt = action["Transitions"].get("NextAction")
        if nxt:
            assert nxt in identifiers


def test_decision_receipt_schema() -> None:
    schema = json.loads((SCHEMAS / "decision-receipt.schema.json").read_text(encoding="utf-8"))
    out = handle_airwallex({"tool": "get_wallet_balances", "arguments": {}})
    Draft202012Validator(schema).validate(out["receipt"])
