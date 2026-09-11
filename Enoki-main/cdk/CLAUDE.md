# CDK Infrastructure

Two stacks, both deployed via `cdk deploy --all` or GitHub Actions on push to `main`.

- `stacks/backend_stack.py` — ECS Fargate, RDS, ALB, ECR, IAM, security groups, CloudWatch
- `stacks/frontend_stack.py` — S3, CloudFront
- `app.py` — stack entrypoint; `cdk.json` holds context (cert ARN, account, region)

Most resources use `RemovalPolicy.RETAIN` — deleting the stack does not destroy data or DNS-critical infrastructure.

## Dev DB access

RDS is not publicly accessible. Use `./deploy/run-remote.sh db` to open a `psql` session via ECS Exec.
