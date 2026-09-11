#!/usr/bin/env python3
import aws_cdk as cdk
from stacks.backend_stack import EnokiBackendStack
from stacks.frontend_stack import EnokiFrontendStack

app = cdk.App()

env = cdk.Environment(
    account=app.node.try_get_context("account") or "014468369263",
    region="us-east-1",
)

EnokiBackendStack(app, "EnokiBackend", env=env)
EnokiFrontendStack(app, "EnokiFrontend", env=env)

app.synth()
