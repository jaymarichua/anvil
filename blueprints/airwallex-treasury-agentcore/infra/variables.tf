variable "aws_region" {
  type        = string
  description = "Deployment region. This blueprint is Sydney-only."
  default     = "ap-southeast-2"

  validation {
    condition     = var.aws_region == "ap-southeast-2"
    error_message = "Airwallex treasury AgentCore must run in ap-southeast-2."
  }
}

variable "name_prefix" {
  type        = string
  description = "Prefix applied to named resources."
  default     = "anvil-airwallex"
}

variable "audit_retention_days" {
  type        = number
  description = "Object Lock retention for WORM audit objects."
  default     = 2555
}

variable "log_retention_days" {
  type        = number
  description = "CloudWatch Logs retention."
  default     = 14
}

variable "vpc_cidr" {
  type        = string
  description = "CIDR for the private AgentCore VPC."
  default     = "10.42.0.0/16"
}
