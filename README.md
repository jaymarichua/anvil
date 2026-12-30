# anvil

Offline-verifiable AWS Bedrock AgentCore control planes for regulated treasury, Amazon Connect, and CFO governance. All runtimes default to Sydney (`ap-southeast-2`). Validation does not call AWS or Airwallex.

## Architecture

```mermaid
flowchart TB
  subgraph sydney["ap-southeast-2"]
    subgraph awx["Airwallex treasury"]
      GW["AgentCore Gateway MCP tools"]
      INT["Pre-commit interceptor"]
      MEM1["AgentCore Memory + receipts"]
      GW --> INT --> MEM1
    end
    subgraph cx["Amazon Connect"]
      FLOW["Contact flow"]
      REDACT["PII redaction"]
      STEP["Step-up / queue transfer"]
      FLOW --> REDACT --> STEP
    end
    subgraph gov["CFO governance"]
      CEDAR["Cedar-style evaluator"]
      RES["au. / Sydney residency"]
      LEDGER["SHA-256 WORM ledger"]
      CEDAR --> RES --> LEDGER
    end
  end
  CLI["anvil bench / demo / audit"] --> awx
  CLI --> cx
  CLI --> gov
```

## Blueprints

| Path | Role |
| --- | --- |
| `blueprints/airwallex-treasury-agentcore` | MCP tools `create_beneficiary`, `lock_fx_quote`, `initiate_transfer`, `get_wallet_balances`. Decimal ISO-4217 checks, 25 bp FX slippage guard, idempotency replay, dual control at AUD 10,000. |
| `blueprints/connect-voice-agentcore` | Connect Lambda bridge. Redacts TFN, BSB/account, PAN, email, and phone before memory writes. Step-up on fraud, high-value disputes, vulnerable-customer cues, and low confidence. |
| `blueprints/apra-cfo-governance-agentcore` | Policy decisions `ALLOW`, `HOLD_FOR_APPROVAL`, `DENY` mapped to CPS 230, CPS 234, and APP 8. Hash-chained decision ledger. |

Each blueprint ships Sydney Terraform: KMS CMK, least-privilege IAM, and the network or Connect wiring for that plane.

## CLI

```bash
python -m pip install -e ".[dev]"
anvil bench
anvil demo
anvil audit --demo
```

`anvil bench` runs 35 end-to-end and adversarial scenarios, including prompt-injected payout, Connect PII leak / step-up bypass, non-Sydney egress, and hash-chain tamper detection.

## Measured bench

Local run, CPython 3.12, no network:

```
scenarios     35
passed        35
failed        0
adversarial   25
caught        25
catch_rate    100.0%
latency_us    min=17.284 p50=109.005 p99=297.162 max=297.162
```

Latency is interceptor and handler time in-process, in microseconds.

## Verify

```bash
ruff check src tests
mypy --strict src/anvil
pytest
terraform fmt -check -recursive blueprints
```

`pytest` validates the Connect contact flow JSON, decision-receipt schema, MCP tool schema, and `terraform validate` for each blueprint.

## Licence

Apache-2.0. See `LICENSE`.
