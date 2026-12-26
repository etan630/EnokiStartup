# AWS Architecture

All infrastructure is defined in `cdk/` and managed by two CloudFormation stacks.

## Traffic flow

```
Internet
  ├── enoki.one, www.enoki.one  →  CloudFront  →  S3 (React SPA)
  └── api.enoki.one             →  ALB         →  ECS Fargate (FastAPI :8000)  →  RDS PostgreSQL
```

## Stacks

| Stack | File | Contains |
|---|---|---|
| `EnokiBackend` | `cdk/stacks/backend_stack.py` | Security groups, RDS, ECR ref, IAM roles, CloudWatch, ECS cluster ref, ECS task definition |
| `EnokiFrontend` | `cdk/stacks/frontend_stack.py` | S3 bucket, CloudFront distribution, ACM cert ref |

## Secrets (SSM Parameter Store, `/enoki/prod/`)

| Parameter | Set by |
|---|---|
| `database-url` | `aws-deploy.sh` (historical); update manually if RDS endpoint changes |
| `openai-api-key` | Set manually |
| `jwt-secret` | Set manually (`openssl rand -hex 32`) |
| `rds-password` | Set by `aws-deploy.sh` (historical); CDK references it |

## DNS (Porkbun)

```
api.enoki.one   CNAME  →  EnokiBackend AlbDnsName output
enoki.one       CNAME  →  EnokiFrontend CloudFrontDomain output
www.enoki.one   CNAME  →  EnokiFrontend CloudFrontDomain output
```
