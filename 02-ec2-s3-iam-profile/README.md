# Lab 02: EC2-to-S3 Least-Privilege Access via IAM Instance Profile

## Overview
This project provisions an S3 bucket, a custom IAM Role with scoped S3 permissions, an IAM Instance Profile, and an EC2 instance using **Terraform** against **LocalStack**. Instead of hardcoding access keys onto a server, the EC2 instance assumes temporary credentials securely through the attached Instance Profile.

### Architecture
```text
[ EC2 Instance ] ──▶ [ IAM Instance Profile ] ──▶ [ IAM Role & Inline Policy ] ──▶ [ S3 Bucket ]
```

## Tech Stack
* **Infrastructure as Code:** Terraform (AWS Provider)
* **Local Cloud Emulation:** LocalStack (Community / Free Tier)
* **CLI Verification:** AWS CLI (`awslocal`)
* **Environment:** Kali Linux VM

## Resources Provisioned
1. `aws_s3_bucket` — Private storage bucket (`kali-localstack-test-bucket`).
2. `aws_iam_role` — Trust policy allowing the EC2 service to assume the role locally.
3. `aws_iam_role_policy` — Scoped permissions (`s3:GetObject`, `s3:PutObject`, `s3:ListBucket`) restricted to the target bucket ARN.
4. `aws_iam_instance_profile` — Bridge resource attaching the IAM Role to the EC2 instance.
5. `aws_instance` — EC2 compute instance configured with `iam_instance_profile`.

## How to Run Locally

1. **Ensure LocalStack is running** on `http://localhost:4566`.
2. **Initialize and apply Terraform:**
   ```bash
   terraform init
   terraform apply -auto-approve
   ```
3. **Verify resources with `awslocal`:**
   ```bash
   awslocal s3 ls
   awslocal iam list-instance-profiles
   awslocal ec2 describe-instances --query "Reservations[].Instances[].IamInstanceProfile"
   ```
4. **Tear down infrastructure:**
   ```bash
   terraform destroy -auto-approve
   ```

## Verification Output
```text
Apply complete! Resources: 5 added, 0 changed, 0 destroyed.
```
![Terraform Apply Complete](./images/resource-creation-complete-terraform-apply.png)

## Troubleshooting & Lessons Learned

* ## 1. **Routing Service Endpoints Locally:** Encountered `403 InvalidClientTokenId` during `CreateRole` while S3 creation succeeded.
 Diagnosed that `iam` was missing from the Terraform `endpoints` block, causing Terraform to send IAM calls outside LocalStack.
 Added `iam` and `ec2` endpoints (`http://localhost:4566`) to resolve.

![Error 403 InvalidClientTockenId](./images/error-403-terraform-apply.png)

* ## 2. **Terraform Resource Referencing:** Resolved `Reference to undeclared resource` errors by verifying HCL block labels
 (`aws_iam_role.ec2_s3_role`) and validating syntax structure with `terraform fmt`.

![Refence of Undeclared Resources](./images/ref-undeclared-resources.png)

* ## 3.  **EC2-IAM Architecture:** Learned why an `aws_iam_instance_profile` wrapper is required between an `aws_iam_role` and an `aws_instance` rather than attaching a role directly.
