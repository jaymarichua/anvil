variable "aws_region" {
  type        = string
  description = "Deployment region. This blueprint is Sydney-only."
  default     = "ap-southeast-2"

  validation {
    condition     = var.aws_region == "ap-southeast-2"
    error_message = "Connect AgentCore must run in ap-southeast-2."
  }
}

variable "name_prefix" {
  type        = string
  description = "Prefix applied to named resources."
  default     = "anvil-connect"
}

variable "lambda_zip_path" {
  type        = string
  description = "Path to the Connect bridge Lambda zip."
  default     = "lambda_placeholder.zip"
}

variable "log_retention_days" {
  type        = number
  description = "CloudWatch Logs retention."
  default     = 14
}

variable "audit_retention_days" {
  type        = number
  description = "Object Lock retention for contact-trace receipts."
  default     = 2555
}
