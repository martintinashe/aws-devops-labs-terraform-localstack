terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
} 

provider "aws" {
  region                      = "us-east-1"
  access_key                  = "mock"
  secret_key                  = "mock"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  s3_use_path_style           = true

# 1. Hook up BOTH S3 and EC2 endpoints inside the container core
  endpoints {
    s3  = "http://localhost:4566"
    ec2 = "http://localhost:4566"
    iam = "http://localhost:4566"
	}
}

resource "aws_s3_bucket" "my_practice_bucket" {
  bucket = "kali-localstack-test-bucket"
}
# 2. create IAM role (trust policy for the ec2 instance to assume the role)
resource "aws_iam_role" "ec2_s3_role" {
name = "ec2_s3_access_role"

assume_role_policy = jsonencode({
	Version = "2012-10-17"
	Statements = [{
	  Effect = "Allow"
	  Principal = {Service = "ec2.amazonaws.com" }
	  Action = "sts:AssumeRole"
	}]
	})
}

# 3. Create the Policy (Permissions: allows S3 actions on your specific bucket)
resource "aws_iam_role_policy" "s3_access" {
  name = "s3_read_write_policy"
  role = aws_iam_role.ec2_s3_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "s3:GetObject",
        "s3:PutObject",
        "s3:ListBucket"
      ]
      Resource = [
        aws_s3_bucket.my_practice_bucket.arn,
        "${aws_s3_bucket.my_practice_bucket.arn}/*"
      ]
    }]
  })
}
# 4. Create the Instance Profile (The wrapper that attaches a Role to an EC2)
resource "aws_iam_instance_profile" "ec2_profile" {
  name = "ec2-s3-instance-profile"
  role = aws_iam_role.ec2_s3_role.name
}

# 5. Define your new virtual server resource block
resource "aws_instance" "my_practice_server" {
  ami           = "ami-df5de7b2" # Standard LocalStack Mock Linux AMI
  instance_type = "t2.micro"
  iam_instance_profile = aws_iam_instance_profile.ec2_profile.name

  tags = {
    Name = "Kali-Sandbox-Server"
  }
}
