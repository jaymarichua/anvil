variable "aws_region" {
  type        = string
  description = "Deployment region. This blueprint is Sydney-only."
  default     = "ap-southeast-2"

  validation {
    condition     = var.aws_region == "ap-southeast-2"
    error_message = "CFO governance AgentCore must run in ap-southeast-2."
  }
}

variable "name_prefix" {
  type        = string
  description = "Prefix applied to named resources."
  default     = "anvil-governance"
}

variable "audit_retention_days" {
  type        = number
  description = "Compliance-mode Object Lock retention for the decision ledger."
  default     = 2555
}

variable "log_retention_days" {
  type        = number
  description = "CloudWatch Logs retention."
  default     = 14
}

variable "vpc_cidr" {
  type        = string
  description = "CIDR for the VPC-only Bedrock and AgentCore path."
  default     = "10.56.0.0/16"
}
