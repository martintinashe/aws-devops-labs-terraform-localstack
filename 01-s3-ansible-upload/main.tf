terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    local = {
      source  = "hashicorp/local"
      version = "~> 2.4"
    }
  }
}

provider "aws" {
  access_key                  = "test"
  secret_key                  = "test"
  region                      = "us-east-1"
  s3_use_path_style           = true
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true

  endpoints {
    s3 = "http://localhost:4566"
  }
}

resource "aws_s3_bucket" "app_bucket" {
  bucket = "my-terraform-localstack-bucket"
}

# Export Terraform output directly as an Ansible variables file
resource "local_file" "ansible_vars" {
  filename = "${path.module}/ansible_vars.yml"
  content  = <<-EOT
    target_bucket_name: "${aws_s3_bucket.app_bucket.bucket}"
    localstack_endpoint: "http://localhost:4566"
  EOT
}
