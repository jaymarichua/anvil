terraform {
  required_version = ">= 1.6.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80.0, < 7.0.0"
    }
  }
}

provider "aws" {
  region                      = var.aws_region
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  access_key                  = "offline"
  secret_key                  = "offline"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_kms_key" "this" {
  description             = "CMK for Connect AgentCore bridge logs, Lambda, and audit"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

resource "aws_kms_alias" "this" {
  name          = "alias/${var.name_prefix}"
  target_key_id = aws_kms_key.this.key_id
}

resource "aws_cloudwatch_log_group" "bridge" {
  name              = "/anvil/${var.name_prefix}/bridge"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.this.arn
}

resource "aws_s3_bucket" "audit" {
  bucket              = "${var.name_prefix}-contact-trace-worm"
  object_lock_enabled = true
}

resource "aws_s3_bucket_versioning" "audit" {
  bucket = aws_s3_bucket.audit.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_object_lock_configuration" "audit" {
  bucket = aws_s3_bucket.audit.id
  rule {
    default_retention {
      mode = "COMPLIANCE"
      days = var.audit_retention_days
    }
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "audit" {
  bucket = aws_s3_bucket.audit.id
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.this.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "audit" {
  bucket                  = aws_s3_bucket.audit.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_iam_role" "lambda" {
  name               = "${var.name_prefix}-bridge"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "lambda" {
  statement {
    sid    = "Logs"
    effect = "Allow"
    actions = [
      "logs:CreateLogStream",
      "logs:PutLogEvents",
    ]
    resources = ["${aws_cloudwatch_log_group.bridge.arn}:*"]
  }

  statement {
    sid    = "AuditWrite"
    effect = "Allow"
    actions = [
      "s3:PutObject",
      "s3:PutObjectRetention",
    ]
    resources = ["${aws_s3_bucket.audit.arn}/*"]
  }

  statement {
    sid    = "UseCmk"
    effect = "Allow"
    actions = [
      "kms:Decrypt",
      "kms:Encrypt",
      "kms:GenerateDataKey",
    ]
    resources = [aws_kms_key.this.arn]
  }
}

resource "aws_iam_role_policy" "lambda" {
  name   = "${var.name_prefix}-bridge"
  role   = aws_iam_role.lambda.id
  policy = data.aws_iam_policy_document.lambda.json
}

resource "aws_lambda_function" "bridge" {
  function_name    = "${var.name_prefix}-bridge"
  role             = aws_iam_role.lambda.arn
  handler          = "anvil.connect_agentcore.handler"
  runtime          = "python3.12"
  filename         = "${path.module}/${var.lambda_zip_path}"
  source_code_hash = filebase64sha256("${path.module}/${var.lambda_zip_path}")
  timeout          = 8
  kms_key_arn      = aws_kms_key.this.arn

  environment {
    variables = {
      ANVIL_REGION  = var.aws_region
      ANVIL_OFFLINE = "1"
    }
  }

  depends_on = [aws_cloudwatch_log_group.bridge]
}

resource "aws_connect_instance" "this" {
  identity_management_type = "CONNECT_MANAGED"
  inbound_calls_enabled    = true
  outbound_calls_enabled   = false
  instance_alias           = "${var.name_prefix}-sydney"
}

resource "aws_lambda_permission" "connect" {
  statement_id  = "AllowConnectInvoke"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.bridge.function_name
  principal     = "connect.amazonaws.com"
  source_arn    = aws_connect_instance.this.arn
}

resource "aws_connect_lambda_function_association" "bridge" {
  function_arn = aws_lambda_function.bridge.arn
  instance_id  = aws_connect_instance.this.id
}
