# Lab 03: Multi-AZ VPC, Firewalls, ALB, Auto Scaling & Route 53 DNS

Provisions a highly available, multi-AZ AWS network architecture using **Terraform** and **Bash**, combining subnet-level stateless filtering, stateful security groups, host-level `iptables` firewall rules, an Application Load Balancer, an Auto Scaling Group, and Route 53 private DNS routing.

## Architecture Overview

- **Networking (`main.tf`):** Custom VPC (`10.0.0.0/16`) spanning two Availability Zones (`us-east-1a`, `us-east-1b`) with two public edge subnets, two private application subnets, an Internet Gateway, and public route table associations.
- **Perimeter & Host Security (`security.tf` & `lb_dns.tf`):**
  - **Network ACL (Stateless):** Allows inbound ports `80`, `443`, and ephemeral return ports (`1024–65535`) on public subnets.
  - **Security Groups (Stateful):** `alb-sg` accepts external HTTP traffic; `web-sg` accepts port `80` strictly from `alb-sg`.
  - **Host Firewall:** Launch template `user_data` applies `iptables` default-drop rules, permitting port `80` solely from the VPC CIDR (`10.0.0.0/16`).
- **High Availability & DNS (`lb_dns.tf`):** Multi-AZ Application Load Balancer (`lab-alb`) distributing traffic across a 2-AZ Auto Scaling Group (`min_size = 2`) with ELB health checks, fronted by a Route 53 private hosted zone (`lab.internal`) and Alias `A` record (`app.lab.internal`).

## Design & Troubleshooting Notes

- **LocalStack Community Coverage Limits (`HTTP 501`):** Initial testing against LocalStack Free Tier returned `501 InternalFailure` on both `elbv2` (`aws_lb`) and Classic `elb` (`aws_elb`) APIs, which require a licensed LocalStack tier. Migrated the stack to standard AWS provider syntax using a dynamic `data "aws_ami"` Amazon Linux 2023 lookup so it deploys cleanly against live AWS.
- **Eliminating Single Points of Failure:** Replaced an initial single-instance backend with a second private subnet (`10.0.20.0/24`) and a Multi-AZ Auto Scaling Group (`health_check_type = "ELB"`) so compute failover matches the ALB layer.
- **Offline HCL Validation:** Verified configuration syntax and resource dependencies offline (`terraform validate`) prior to version-controlling to avoid bandwidth bottlenecks during deployment testing.

## Usage

```bash
# 1. Initialize and validate configuration
terraform init
terraform validate

# 2. Deploy to AWS
terraform apply -auto-approve

# 3. Audit deployed resources via AWS CLI
chmod +x check.sh
./check.sh

# 4. Tear down resources to avoid ongoing charges
terraform destroy -auto-approve
```
