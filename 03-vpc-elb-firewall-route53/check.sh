#!/bin/bash

aws ec2 describe-network-acls --filters "Name=vpc-id,Values=$(aws ec2 describe-vpcs --filters Name=tag:Name,Values=lab-vpc --query 'Vpcs[0].VpcId' --output text)" --query "NetworkAcls[*].NetworkAclId"
aws ec2 describe-security-groups --group-names alb-sg web-sg --query "SecurityGroups[*].[GroupName,GroupId]"
aws elbv2 describe-load-balancers --names lab-alb --query "LoadBalancers[*].[LoadBalancerName,DNSName,State.Code]"
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names lab-web-asg --query "AutoScalingGroups[*].[AutoScalingGroupName,MinSize,DesiredCapacity,length(Instances)]"
aws route53 list-hosted-zones-by-name --dns-name lab.internal --query "HostedZones[*].[Name,Id]"
