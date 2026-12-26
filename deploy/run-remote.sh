#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/env.sh"

usage() {
  cat <<EOF
Usage: $0 <command> [args...]

Commands:
  status                                                             (read-only: print resolved identifiers)
  setup-tenant   --slug <slug> --name <name> --admin-email <email> --admin-password <pw>
  ingest         --tenant <slug> [--scrape] [--summarize] [--embed]
  validate       --tenant <slug>                                     (check summary/embedding completeness)
  shell          <python expression>                                 (run Python in the live container; output is inline)
  db                                                                 (interactive psql session)

Examples:
  $0 setup-tenant --slug mit --name "MIT" --admin-email admin@mit.edu --admin-password s3cure
  $0 ingest --tenant gt --scrape
  $0 ingest --tenant gt --summarize --embed
  $0 shell "import nexus; print('ok')"
EOF
  exit 1
}

[ $# -lt 1 ] && usage

CMD="$1"
shift

# Resolve resource identifiers from CDK stack outputs (CDK is source of truth).
# Values in env.sh serve as fallbacks if the stack describe fails.
_cfn() {  # _cfn KEY [FALLBACK]
  local val
  val=$(aws cloudformation describe-stacks \
    --stack-name EnokiBackend \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" \
    --output text 2>/dev/null)
  if [ -z "$val" ] || [ "$val" = "None" ]; then
    echo "${2:-}"
  else
    echo "$val"
  fi
}

VPC_ID=$(aws ec2 describe-vpcs --filters "Name=isDefault,Values=true" --query 'Vpcs[0].VpcId' --output text)
SUBNET_ID=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC_ID" --query 'Subnets[0].SubnetId' --output text)

ECS_CLUSTER=$(   _cfn ClusterName      "$ECS_CLUSTER")
ECS_TASK_FAMILY=$(_cfn TaskFamily      "$ECS_TASK_FAMILY")
SG_ECS_ID=$(     _cfn EcsSecurityGroupId)
SG_ECS_ID="${SG_ECS_ID:-$(aws ec2 describe-security-groups \
  --filters "Name=group-name,Values=$SG_ECS" \
  --query 'SecurityGroups[0].GroupId' --output text)}"

run_task() {
  local CMD_OVERRIDE="$1"
  echo "Running ECS task: $CMD_OVERRIDE"
  TASK_ARN=$(aws ecs run-task \
    --cluster "$ECS_CLUSTER" \
    --task-definition "$ECS_TASK_FAMILY" \
    --launch-type FARGATE \
    --network-configuration "awsvpcConfiguration={subnets=[$SUBNET_ID],securityGroups=[$SG_ECS_ID],assignPublicIp=ENABLED}" \
    --overrides "{\"containerOverrides\":[{\"name\":\"$APP_NAME\",\"command\":$CMD_OVERRIDE}]}" \
    --query 'tasks[0].taskArn' --output text)
  echo "Task started: $TASK_ARN"
  echo "View logs: aws logs tail /ecs/$APP_NAME --follow"
}

_ecs_exec() {
  local CMD_STR="$1"
  local ECS_SERVICE
  ECS_SERVICE=$(_cfn ServiceName "$APP_NAME-service")
  local TASK_ARN
  TASK_ARN=$(aws ecs list-tasks \
    --cluster "$ECS_CLUSTER" \
    --service-name "$ECS_SERVICE" \
    --query 'taskArns[0]' --output text)
  aws ecs execute-command \
    --cluster "$ECS_CLUSTER" \
    --task "$TASK_ARN" \
    --container "$APP_NAME" \
    --command "/bin/bash -c '$CMD_STR'" \
    --interactive
}

case "$CMD" in
  status)
    echo "cluster:     $ECS_CLUSTER"
    echo "task family: $ECS_TASK_FAMILY"
    echo "sg (ecs):    $SG_ECS_ID"
    echo "subnet:      $SUBNET_ID"
    ;;
  setup-tenant)
    run_task "[\"python\",\"scripts/setup_tenant.py\",$( printf ',"%s"' "$@" | sed 's/^,//' )]"
    ;;
  ingest)
    run_task "[\"python\",\"scripts/run_ingestion.py\",$( printf ',"%s"' "$@" | sed 's/^,//' )]"
    ;;
  validate)
    _ecs_exec "python scripts/validate_ingestion.py $*"
    ;;
  shell)
    _ecs_exec "python -c '$*'"
    ;;
  db)
    _ecs_exec 'psql $DATABASE_URL'
    ;;
  *)
    echo "Unknown command: $CMD"
    usage
    ;;
esac
