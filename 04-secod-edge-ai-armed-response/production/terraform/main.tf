locals {
  prefix = terraform.workspace == "default" ? "secod-nvr" : "secod-${terraform.workspace}"
}

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "SecOD"
      Product     = "SecOD - AI-Verified Security on Demand"
      Environment = "Lab"
      ManagedBy   = "Terraform"
    }
  }
}

variable "aws_region" {
  default = "af-south-1"
}

variable "sender_email" {
  description = "Verified Amazon SES sender identity"
  type        = string
}

variable "securico_dispatch_email" {
  description = "SECURICO control-room email-to-ticket endpoint"
  type        = string
}

resource "random_id" "suffix" {
  byte_length = 4
}

resource "aws_s3_bucket" "evidence_vault" {
  bucket        = "${local.prefix}-evidence-${random_id.suffix.hex}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "evidence_block" {
  bucket                  = aws_s3_bucket.evidence_vault.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "evidence_sse" {
  bucket = aws_s3_bucket.evidence_vault.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "evidence_lifecycle" {
  bucket = aws_s3_bucket.evidence_vault.id
  rule {
    id     = "extend-dispatched-evidence-7d"
    status = "Enabled"
    filter {
      tag {
        key   = "retention"
        value = "7d"
      }
    }
    expiration {
      days = 7
    }
  }
  rule {
    id     = "purge-evidence-after-24h"
    status = "Enabled"
    filter {}
    expiration {
      days = 1
    }
  }
}

resource "aws_sqs_queue" "incident_dlq" {
  name                        = "${local.prefix}-incidents-dlq.fifo"
  fifo_queue                  = true
  content_based_deduplication = true
}

resource "aws_sqs_queue" "incident_queue" {
  name                        = "${local.prefix}-incidents.fifo"
  fifo_queue                  = true
  content_based_deduplication = true
  visibility_timeout_seconds  = 60

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.incident_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_dynamodb_table" "tenant_subscriptions" {
  name         = "${local.prefix}-tenant-subscriptions"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "site_id"

  attribute {
    name = "site_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "incidents_log" {
  name         = "${local.prefix}-incidents-log"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "incident_id"

  attribute {
    name = "incident_id"
    type = "S"
  }
}

resource "aws_dynamodb_table" "site_heartbeats" {
  name             = "${local.prefix}-site-heartbeats"
  billing_mode     = "PAY_PER_REQUEST"
  hash_key         = "site_id"
  stream_enabled   = true
  stream_view_type = "OLD_IMAGE"

  attribute {
    name = "site_id"
    type = "S"
  }

  ttl {
    attribute_name = "ttl_epoch"
    enabled        = true
  }
}

# Multi-Tenant Edge Appliance IAM Role (Strict Prefix Isolation via PrincipalTag)
data "aws_caller_identity" "current" {}

resource "aws_iam_role" "edge_tenant_role" {
  name = "secod-edge-node-tenant-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
      Condition = { StringLike = { "aws:RequestTag/site_id" = "*" } }
    }]
  })
}

resource "aws_iam_role_policy" "edge_tenant_policy" {
  name = "secod-edge-prefix-isolation"
  role = aws_iam_role.edge_tenant_role.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteOnlyToOwnSitePrefix"
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${aws_s3_bucket.evidence_vault.arn}/$${aws:PrincipalTag/site_id}/*"
      },
      {
        Sid      = "PublishIncidentToFifoQueue"
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = aws_sqs_queue.incident_queue.arn
      },
      {
        Sid      = "UpdateOwnSiteHeartbeatOnly"
        Effect   = "Allow"
        Action   = ["dynamodb:PutItem", "dynamodb:UpdateItem"]
        Resource = aws_dynamodb_table.site_heartbeats.arn
        Condition = {
          "ForAllValues:StringEquals" = {
            "dynamodb:LeadingKeys" = ["$${aws:PrincipalTag/site_id}"]
          }
        }
      }
    ]
  })
}
