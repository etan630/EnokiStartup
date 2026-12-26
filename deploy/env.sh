#!/usr/bin/env bash
# Deployment configuration — source this before running other deploy scripts.

export AWS_PROFILE="default"
export AWS_REGION="us-east-1"
export APP_NAME="enoki"

# Fallbacks used by run-remote.sh when CDK stack outputs are unavailable.
# CDK is the source of truth; these should match cdk/stacks/backend_stack.py.
export ECS_CLUSTER="${APP_NAME}-cluster"
export ECS_TASK_FAMILY="${APP_NAME}-api"
export SG_ECS="${APP_NAME}-sg-ecs"
