output "aws_region" {
  value = var.aws_region
}

output "connect_instance_id" {
  value = aws_connect_instance.this.id
}

output "lambda_arn" {
  value = aws_lambda_function.bridge.arn
}

output "kms_key_arn" {
  value = aws_kms_key.this.arn
}

output "audit_bucket" {
  value = aws_s3_bucket.audit.bucket
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.bridge.name
}
