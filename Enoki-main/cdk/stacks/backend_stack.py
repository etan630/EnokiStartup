from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import (
    aws_certificatemanager as acm,
    aws_ec2 as ec2,
    aws_ecr as ecr,
    aws_ecs as ecs,
    aws_elasticloadbalancingv2 as elbv2,
    aws_iam as iam,
    aws_logs as logs,
    aws_rds as rds,
    aws_ssm as ssm,
)
from constructs import Construct

_APP = "enoki"
_SSM = f"/{_APP}/prod"
_DOMAIN = "enoki.one"


class EnokiBackendStack(cdk.Stack):
    """ECS Fargate API, RDS, ECR, security groups, IAM, and CloudWatch."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs: object) -> None:
        super().__init__(scope, construct_id, **kwargs)

        cert_arn: str | None = self.node.try_get_context("cert_arn")
        if not cert_arn or "YOUR_CERT_ID" in cert_arn:
            raise ValueError(
                "Set 'cert_arn' in cdk/cdk.json to the ACM certificate ARN for *.enoki.one. "
                "The cert must be in us-east-1 and already validated."
            )

        # Default VPC: existing infrastructure was deployed here.
        # A custom VPC with private subnets would be a future improvement.
        vpc = ec2.Vpc.from_lookup(self, "Vpc", is_default=True)

        # ── Security groups ──────────────────────────────────────────────────
        sg_alb = ec2.SecurityGroup(
            self, "SgAlb",
            vpc=vpc,
            security_group_name=f"{_APP}-sg-alb",
            description="ALB: public HTTP/HTTPS",  # note: actual SG in AWS has "ALB public access" (immutable, permanent drift)
        )
        sg_alb.apply_removal_policy(cdk.RemovalPolicy.RETAIN)
        sg_alb.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(80))
        sg_alb.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(443))

        sg_ecs = ec2.SecurityGroup(
            self, "SgEcs",
            vpc=vpc,
            security_group_name=f"{_APP}-sg-ecs",
            description="ECS tasks: port 8000 from ALB",  # note: actual SG has "ECS tasks" (immutable, permanent drift)
        )
        sg_ecs.apply_removal_policy(cdk.RemovalPolicy.RETAIN)
        sg_ecs.add_ingress_rule(sg_alb, ec2.Port.tcp(8000))

        sg_rds = ec2.SecurityGroup(
            self, "SgRds",
            vpc=vpc,
            security_group_name=f"{_APP}-sg-rds",
            description="RDS: port 5432 from ECS",  # note: actual SG has "RDS access from ECS" (immutable, permanent drift)
        )
        sg_rds.apply_removal_policy(cdk.RemovalPolicy.RETAIN)
        sg_rds.add_ingress_rule(sg_ecs, ec2.Port.tcp(5432))

        # ── RDS PostgreSQL ───────────────────────────────────────────────────
        db = rds.DatabaseInstance(
            self, "Db",
            engine=rds.DatabaseInstanceEngine.postgres(
                version=rds.PostgresEngineVersion.VER_16,
            ),
            instance_type=ec2.InstanceType.of(
                ec2.InstanceClass.T3, ec2.InstanceSize.MICRO
            ),
            vpc=vpc,
            subnet_group=rds.SubnetGroup.from_subnet_group_name(
                self, "SubnetGroup", "default"
            ),
            security_groups=[sg_rds],
            instance_identifier=f"{_APP}-db",
            database_name=_APP,
            credentials=rds.Credentials.from_username(
                _APP,
                password=cdk.SecretValue.ssm_secure(f"{_SSM}/rds-password"),
            ),
            allocated_storage=20,
            storage_type=rds.StorageType.GP3,
            backup_retention=cdk.Duration.days(7),
            deletion_protection=True,
            publicly_accessible=False, # access through vpc, ecs exec instead

            multi_az=False,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        # ── ECR ─────────────────────────────────────────────────────────────
        ecr_repo = ecr.Repository(
            self, "ApiRepo",
            repository_name=f"{_APP}-api",
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        # ── IAM ─────────────────────────────────────────────────────────────
        exec_role = iam.Role(
            self, "ExecRole",
            role_name=f"{_APP}-ecs-exec-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonECSTaskExecutionRolePolicy"
                )
            ],
        )
        exec_role.add_to_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter", "ssm:GetParameters"],
            resources=[
                f"arn:aws:ssm:{self.region}:{self.account}:parameter{_SSM}/*"
            ],
        ))
        exec_role.add_to_policy(iam.PolicyStatement(
            actions=["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
            resources=[
                f"arn:aws:logs:{self.region}:{self.account}:log-group:/ecs/{_APP}:*"
            ],
        ))

        # Task role: SSM permissions are required for ECS Exec (interactive shell access).
        # Other AWS API access should be added here if the application needs it at runtime.
        task_role = iam.Role(
            self, "TaskRole",
            role_name=f"{_APP}-ecs-task-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
        )
        task_role.add_to_policy(iam.PolicyStatement(
            actions=[
                "ssmmessages:CreateControlChannel",
                "ssmmessages:CreateDataChannel",
                "ssmmessages:OpenControlChannel",
                "ssmmessages:OpenDataChannel",
            ],
            resources=["*"],  # SSM message channels have no resource-level scoping
        ))

        # ── CloudWatch log group ─────────────────────────────────────────────
        log_group = logs.LogGroup(
            self, "ApiLogs",
            log_group_name=f"/ecs/{_APP}",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        # ── ECS cluster ──────────────────────────────────────────────────────
        cluster = ecs.Cluster(
            self, "Cluster",
            cluster_name=f"{_APP}-cluster",
            vpc=vpc,
        )
        cluster.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        # ── ECS task definition ──────────────────────────────────────────────
        image_tag = self.node.try_get_context("image_tag") or "latest"

        task_def = ecs.FargateTaskDefinition(
            self, "TaskDef",
            family=f"{_APP}-api",
            cpu=256,
            memory_limit_mib=512,
            execution_role=exec_role,
            task_role=task_role,
        )
        task_def.add_container(
            _APP,
            image=ecs.ContainerImage.from_ecr_repository(ecr_repo, tag=image_tag),
            port_mappings=[ecs.PortMapping(container_port=8000)],
            secrets={
                "DATABASE_URL": ecs.Secret.from_ssm_parameter(
                    ssm.StringParameter.from_secure_string_parameter_attributes(
                        self, "ParamDbUrl",
                        parameter_name=f"{_SSM}/database-url",
                    )
                ),
                "OPENAI_API_KEY": ecs.Secret.from_ssm_parameter(
                    ssm.StringParameter.from_secure_string_parameter_attributes(
                        self, "ParamOpenAiKey",
                        parameter_name=f"{_SSM}/openai-api-key",
                    )
                ),
                "JWT_SECRET": ecs.Secret.from_ssm_parameter(
                    ssm.StringParameter.from_secure_string_parameter_attributes(
                        self, "ParamJwtSecret",
                        parameter_name=f"{_SSM}/jwt-secret",
                    )
                ),
            },
            environment={
                "LOG_LEVEL": "INFO",
                "CORS_ORIGINS": f"https://{_DOMAIN},https://www.{_DOMAIN}",
            },
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="api",
                log_group=log_group,
            ),
        )

        # Shared subnet selection: ALB and service must use the same AZs.
        # Restricting to 2 AZs (the minimum for an ALB) also reduces public IPv4 costs.
        active_subnets = vpc.public_subnets[:2]

        # ── ECS Fargate service ──────────────────────────────────────────────
        # Owning the service in CDK means `cdk deploy` handles the rolling
        # deployment and monitors stability — no separate aws ecs update-service.
        service = ecs.FargateService(
            self, "Service",
            service_name=f"{_APP}-service",
            cluster=cluster,
            task_definition=task_def,
            security_groups=[sg_ecs],
            desired_count=1,
            assign_public_ip=True,
            enable_execute_command=True,
            vpc_subnets=ec2.SubnetSelection(subnets=active_subnets),
            # 100/200: new task starts before old one stops → zero-downtime rolling deploy.
            # Default 50/200 would let the old task stop first, causing a gap with desired=1.
            min_healthy_percent=100,
            max_healthy_percent=200,
            # Roll back automatically if consecutive tasks fail health checks, rather than
            # retrying indefinitely and blocking future deployments.
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
        )

        # ── ALB ──────────────────────────────────────────────────────────────
        # RETAIN: ALB DNS name is referenced in Route 53 for api.enoki.one.
        # Recreating produces a new DNS name requiring a DNS record update.
        alb = elbv2.ApplicationLoadBalancer(
            self, "Alb",
            vpc=vpc,
            internet_facing=True,
            load_balancer_name=f"{_APP}-alb",
            security_group=sg_alb,
            vpc_subnets=ec2.SubnetSelection(subnets=active_subnets),
        )
        alb.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        # Target group — Fargate uses IP targets (awsvpc network mode).
        # RETAIN: losing the TG would deregister all tasks and drop traffic.
        target_group = elbv2.ApplicationTargetGroup(
            self, "TargetGroup",
            target_group_name=f"{_APP}-tg",
            vpc=vpc,
            port=8000,
            protocol=elbv2.ApplicationProtocol.HTTP,
            target_type=elbv2.TargetType.IP,
            health_check=elbv2.HealthCheck(
                path="/health",
                interval=cdk.Duration.seconds(30),
                healthy_threshold_count=2,
                unhealthy_threshold_count=3,
            ),
        )
        target_group.node.default_child.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        # Register ECS tasks with the target group.
        # Adds LoadBalancers to the ECS service CloudFormation definition —
        # triggers a service replacement on first deploy (intentional; ~30s drain).
        target_group.add_target(
            service.load_balancer_target(
                container_name=_APP,
                container_port=8000,
            )
        )

        # HTTP → HTTPS redirect
        http_listener = alb.add_listener(
            "HttpListener",
            port=80,
            default_action=elbv2.ListenerAction.redirect(
                protocol="HTTPS",
                port="443",
                permanent=True,
            ),
        )
        http_listener.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        # HTTPS → target group, using the shared *.enoki.one wildcard cert
        cert = acm.Certificate.from_certificate_arn(self, "AlbCert", cert_arn)
        https_listener = alb.add_listener(
            "HttpsListener",
            port=443,
            certificates=[cert],
            default_target_groups=[target_group],
        )
        https_listener.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        # ── Outputs ──────────────────────────────────────────────────────────
        cdk.CfnOutput(self, "ClusterName",
            value=cluster.cluster_name,
            description="ECS cluster name",
        )
        cdk.CfnOutput(self, "ServiceName",
            value=f"{_APP}-service",
            description="ECS service name",
        )
        cdk.CfnOutput(self, "TaskFamily",
            value=f"{_APP}-api",
            description="ECS task definition family",
        )
        cdk.CfnOutput(self, "EcsSecurityGroupId",
            value=sg_ecs.security_group_id,
            description="ECS task security group (needed for run-remote.sh run-task calls)",
        )
        cdk.CfnOutput(self, "EcrRepoUri",
            value=ecr_repo.repository_uri,
            description="ECR repository URI for Docker push",
        )
        cdk.CfnOutput(self, "DbEndpoint",
            value=db.db_instance_endpoint_address,
            description="RDS endpoint address",
        )
        cdk.CfnOutput(self, "AlbDnsName",
            value=alb.load_balancer_dns_name,
            description="ALB DNS name — point api.enoki.one CNAME here",
        )
