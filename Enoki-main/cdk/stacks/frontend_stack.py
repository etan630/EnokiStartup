from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import (
    aws_certificatemanager as acm,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_s3 as s3,
)
from constructs import Construct

_APP = "enoki"
_DOMAIN = "enoki.one"


class EnokiFrontendStack(cdk.Stack):
    """S3 static hosting and CloudFront CDN for the React SPA."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs: object) -> None:
        super().__init__(scope, construct_id, **kwargs)

        cert_arn: str | None = self.node.try_get_context("cert_arn")
        if not cert_arn or "YOUR_CERT_ID" in cert_arn:
            raise ValueError(
                "Set 'cert_arn' in cdk/cdk.json to the ACM certificate ARN for enoki.one. "
                "The cert must be in us-east-1 and already validated."
            )

        # ── S3 bucket ────────────────────────────────────────────────────────
        # Uses S3 website hosting mode (not OAC) so CloudFront can use an
        # HTTP custom origin — required for SPA routing (404 → index.html).
        bucket = s3.Bucket(
            self, "FrontendBucket",
            bucket_name=f"{_APP}-frontend-{self.account}",
            website_index_document="index.html",
            website_error_document="index.html",
            public_read_access=True,
            block_public_access=s3.BlockPublicAccess(
                block_public_acls=False,
                ignore_public_acls=False,
                block_public_policy=False,
                restrict_public_buckets=False,
            ),
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        # ── ACM certificate (existing, DNS-validated) ────────────────────────
        cert = acm.Certificate.from_certificate_arn(self, "Cert", cert_arn)

        # ── CloudFront distribution ──────────────────────────────────────────
        # RETAIN: destroying and recreating would produce a new distribution ID
        # and a new *.cloudfront.net domain, requiring DNS record updates.
        distribution = cloudfront.Distribution(
            self, "CfDistribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.HttpOrigin(
                    f"{bucket.bucket_name}.s3-website-{self.region}.amazonaws.com",
                    protocol_policy=cloudfront.OriginProtocolPolicy.HTTP_ONLY,
                ),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
                allowed_methods=cloudfront.AllowedMethods.ALLOW_GET_HEAD,
            ),
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/index.html",
                    ttl=cdk.Duration.seconds(0),
                )
            ],
            domain_names=[_DOMAIN, f"www.{_DOMAIN}"],
            certificate=cert,
            comment=f"{_APP} frontend",
            minimum_protocol_version=cloudfront.SecurityPolicyProtocol.TLS_V1_2_2021,
        )
        distribution.apply_removal_policy(cdk.RemovalPolicy.RETAIN)

        # ── Outputs ──────────────────────────────────────────────────────────
        # Used by GitHub Actions (deploy-frontend.yml) to sync and invalidate.
        cdk.CfnOutput(self, "BucketName",
            value=bucket.bucket_name,
            description="S3 bucket for frontend assets",
        )
        cdk.CfnOutput(self, "DistributionId",
            value=distribution.distribution_id,
            description="CloudFront distribution ID for cache invalidation",
        )
        cdk.CfnOutput(self, "CloudFrontDomain",
            value=distribution.distribution_domain_name,
            description="CloudFront domain — point enoki.one and www.enoki.one CNAME here",
        )
