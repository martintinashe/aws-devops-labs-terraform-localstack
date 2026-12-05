# Lab 01: S3 Bucket Provisioning & File Automation (Terraform + Ansible)

Provisions an Amazon S3 bucket in **LocalStack** using **Terraform**, then automates file creation and bucket upload workflows using an **Ansible** playbook and **`awslocal`**.

## Architecture Overview

- **Infrastructure Provisioning (`main.tf`):** Configures the AWS provider against LocalStack (`http://localhost:4566`) and deploys a private S3 bucket with versioning/tagging.
- **Configuration & Upload Automation (`playbook.yml`):** Uses Ansible (`amazon.aws.s3_object` / `command` with `awslocal`) to generate sample artifacts and upload them idempotently to the provisioned bucket.

## Prerequisites

- LocalStack running locally (`localstack start -d`)
- Terraform (`>= 1.5`)
- Ansible (`ansible-core` + `amazon.aws` collection) and `awscli-local` (`awslocal`)

## Troubleshooting & Lessons Learned

- **S3 Path-Style Addressing:** LocalStack requires `s3_use_path_style = true` in the Terraform provider (and explicit `endpoint_url: http://localhost:4566` in Ansible) to prevent virtual-hosted subdomain resolution failures.
- **Ansible `boto3` Environment Mismatch:** Ensure `boto3` and `botocore` are installed in the same Python interpreter used by `ansible-playbook` (`ansible --version` shows the active Python path) before running `amazon.aws` modules.
- **Decoupling Terraform & Ansible Variables:** Passed the Terraform-provisioned bucket name dynamically via `ansible-playbook playbook.yml -e "bucket_name=$(terraform output -raw bucket_name)"` to avoid hardcoding resource names across tools.


## Usage

```bash
# 1. Provision the S3 bucket with Terraform
terraform init
terraform apply -auto-approve

# 2. Run the Ansible playbook to upload files
ansible-playbook playbook.yml

# 3. Verify uploaded objects in LocalStack
awslocal s3 ls s3://<your-bucket-name> --recursive

# 4. Tear down resources
terraform destroy -auto-approve
```
