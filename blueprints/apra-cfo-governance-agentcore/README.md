# CFO governance control plane

Sydney (`ap-southeast-2`) policy plane for CFO and risk decisions. `src/anvil/governance_plane.py` evaluates Cedar-style policies to `ALLOW`, `HOLD_FOR_APPROVAL`, or `DENY`.

Controls map to CPS 230 operational risk, CPS 234 information security, and Privacy Act APP 8 residency. Model IDs must be `au.` prefixed or Sydney-scoped. Destinations outside `ap-southeast-2` are denied.

Decisions append to a SHA-256 hash-chained ledger. `anvil audit --demo` replays the chain and confirms tamper detection.

Terraform in `infra/` provides VPC-only Bedrock and AgentCore endpoints, COMPLIANCE-mode Object Lock, and a CMK.
