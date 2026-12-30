# Airwallex treasury on Bedrock AgentCore

Sydney (`ap-southeast-2`) control plane for multi-currency balances, beneficiary registration, FX quote lock, and payout commit.

Runtime: `src/anvil/airwallex_agentcore.py` (`handler`). Gateway MCP tools: `create_beneficiary`, `lock_fx_quote`, `initiate_transfer`, `get_wallet_balances`.

The pre-commit interceptor enforces ISO-4217 minor units with `Decimal`, a 25 bp FX slippage guard, idempotency-key replay, and dual control at AUD 10,000 equivalent. Prompt text is untrusted.

Terraform in `infra/` provisions least-privilege IAM, a KMS CMK, VPC endpoints, a COMPLIANCE-mode Object Lock audit bucket, a Secrets Manager placeholder, and 14-day CloudWatch Logs.

Validation is offline. This blueprint does not call Airwallex or AWS.
