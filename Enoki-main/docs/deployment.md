# Deployment Guide

## Prerequisites

- AWS CLI configured (default profile points to the `014468369263` account)
- CDK CLI: `npm install -g aws-cdk`
- Docker (for manual backend deploys)
- Node.js 20+ (for manual frontend deploys)
- [AWS Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html) — required for `run-remote.sh shell`, `validate`, and `db` (ECS Exec)

## Day-to-day (push to deploy)

Pushing to `main` triggers GitHub Actions automatically:

| Changed files | Workflow | What happens |
|---|---|---|
| `nexus/**`, `Dockerfile`, `requirements.txt`, `cdk/**` | `deploy-backend.yml` | Builds image → pushes to ECR → `cdk deploy EnokiBackend --context image_tag=<sha>` → ECS rolling deploy |
| `frontend/**` | `deploy-frontend.yml` | Builds SPA → injects API URL → syncs to S3 → invalidates CloudFront |
| `cdk/**` (PR only) | `cdk-diff.yml` | Posts `cdk diff` as a PR comment |

## Infrastructure changes

CDK changes (security groups, memory, new env vars, etc.) require a manual deploy:

```bash
cd cdk
pip install -r requirements.txt   # first time
cdk diff                           # review changes
cdk deploy EnokiBackend            # or EnokiFrontend, or --all
```

## Operational tasks

Run one-off tasks against the live ECS cluster:

```bash
# Provision a new tenant
./deploy/run-remote.sh setup-tenant --slug mit --name "MIT" --admin-email admin@mit.edu --admin-password s3cure

# Run ingestion for a tenant (runs as an isolated Fargate task; logs at /ecs/enoki)
./deploy/run-remote.sh ingest --tenant gt --scrape
./deploy/run-remote.sh ingest --tenant gt --summarize --embed

# Check ingestion completeness (ECS Exec — output is inline)
./deploy/run-remote.sh validate --tenant gt

# Arbitrary Python in the live container (ECS Exec — output is inline)
./deploy/run-remote.sh shell "import nexus; print('ok')"

# Interactive psql session (ECS Exec)
./deploy/run-remote.sh db

# Stream logs (useful for ingest/setup-tenant which run as Fargate tasks)
MSYS_NO_PATHCONV=1 aws logs tail /ecs/enoki --follow
```

## Rollback

Each deployment pins an exact git SHA in the ECS task definition. To roll back, redeploy with a previous SHA:

```bash
cd cdk
cdk deploy EnokiBackend --context image_tag=<previous-git-sha>
```

To find a previous SHA: `git log --oneline`
