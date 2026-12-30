output "aws_region" {
  value = var.aws_region
}

output "kms_key_arn" {
  value = aws_kms_key.this.arn
}

output "audit_bucket" {
  value = aws_s3_bucket.audit.bucket
}

output "airwallex_secret_arn" {
  value = aws_secretsmanager_secret.airwallex.arn
}

output "runtime_role_arn" {
  value = aws_iam_role.runtime.arn
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.runtime.name
}

output "vpc_id" {
  value = aws_vpc.this.id
}
