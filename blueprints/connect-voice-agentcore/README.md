# Amazon Connect and Bedrock AgentCore

Sydney (`ap-southeast-2`) contact-centre bridge. Amazon Connect invokes `src/anvil/connect_agentcore.py` as a Lambda `STRING_MAP` handler.

PII redaction (TFN, BSB/account, PAN/Luhn, email, phone) runs before any memory write. Step-up or human transfer fires on fraud flags, high-value disputes, vulnerable-customer cues, and low ASR confidence. Attempts to skip verification are denied.

Contact flow: `flows/regulated-banking-agentcore-flow.json`. Terraform in `infra/` wires the Connect instance, Lambda association, KMS, and WORM contact-trace bucket.
