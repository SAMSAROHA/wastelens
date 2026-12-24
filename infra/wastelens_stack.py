"""AWS CDK stack for WasteLens."""
from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_apigateway as apigw
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subs
from aws_cdk import aws_stepfunctions as sfn
from aws_cdk import aws_stepfunctions_tasks as tasks
from constructs import Construct

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class WasteLensStack(Stack):
    """Serverless WasteLens stack: detectors, Step Functions, Bedrock, API, and UI."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        model_id = self.node.try_get_context("model_id") or "anthropic.claude-3-haiku-20240307-v1:0"
        dry_run = str(self.node.try_get_context("dry_run") or "true").lower()
        schedule_ctx = str(self.node.try_get_context("enable_schedule") or "false")
        enable_schedule = schedule_ctx.lower() == "true"
        alert_email = self.node.try_get_context("alert_email")

        # 1. DynamoDB Tables
        findings_table = dynamodb.Table(
            self,
            "FindingsTable",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )
        findings_table.add_global_secondary_index(
            index_name="findingId-index",
            partition_key=dynamodb.Attribute(name="findingId", type=dynamodb.AttributeType.STRING),
        )

        scans_table = dynamodb.Table(
            self,
            "ScansTable",
            partition_key=dynamodb.Attribute(name="accountId", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="scanId", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # 2. SNS Topic
        digest_topic = sns.Topic(self, "DigestTopic", display_name="WasteLens Digest")
        if alert_email:
            digest_topic.add_subscription(subs.EmailSubscription(alert_email))

        # 3. Least-Privilege IAM Roles & Lambdas
        code_asset = lambda_.Code.from_asset(
            str(PROJECT_ROOT),
            exclude=[
                ".venv",
                ".venv/*",
                "frontend",
                "frontend/*",
                "frontend-old",
                "frontend-old/*",
                "cdk.out",
                "cdk.out/*",
                ".git",
                ".git/*",
                ".pytest_cache",
                ".pytest_cache/*",
                ".ruff_cache",
                ".ruff_cache/*",
                "tests",
                "tests/*",
                "docs",
                "docs/*",
                "scripts",
                "scripts/*",
                "infra",
                "infra/*",
            ],
        )

        scanner_role = iam.Role(
            self,
            "ScannerRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                )
            ],
        )
        scanner_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "ec2:DescribeVolumes",
                    "ec2:DescribeAddresses",
                    "ec2:DescribeSnapshots",
                    "ec2:DescribeInstances",
                    "ec2:DescribeImages",
                    "ec2:DescribeSecurityGroups",
                    "cloudwatch:GetMetricStatistics",
                    "elasticloadbalancing:DescribeLoadBalancers",
                    "elasticloadbalancing:DescribeTags",
                    "elasticloadbalancing:DescribeTargetGroups",
                    "rds:DescribeDBInstances",
                    "rds:ListTagsForResource",
                    "pricing:GetProducts",
                ],
                resources=["*"],
            )
        )

        scan_fn = lambda_.Function(
            self,
            "ScanFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.scan_handler.handler",
            code=code_asset,
            role=scanner_role,
            memory_size=256,
            timeout=Duration.seconds(60),
        )

        store_fn = lambda_.Function(
            self,
            "StoreFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.store_handler.handler",
            code=code_asset,
            memory_size=256,
            timeout=Duration.seconds(30),
            environment={
                "FINDINGS_TABLE": findings_table.table_name,
                "SCANS_TABLE": scans_table.table_name,
            },
        )
        findings_table.grant_read_write_data(store_fn)
        scans_table.grant_read_write_data(store_fn)

        explainer_role = iam.Role(
            self,
            "ExplainerRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                )
            ],
        )
        explainer_role.add_to_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"],
                resources=["*"],
            )
        )
        explain_fn = lambda_.Function(
            self,
            "ExplainFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.explain_handler.handler",
            code=code_asset,
            role=explainer_role,
            memory_size=256,
            timeout=Duration.seconds(60),
            environment={
                "MODEL_ID": model_id,
                "FINDINGS_TABLE": findings_table.table_name,
            },
        )
        findings_table.grant_write_data(explain_fn)

        digest_fn = lambda_.Function(
            self,
            "DigestFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.digest_handler.handler",
            code=code_asset,
            memory_size=128,
            timeout=Duration.seconds(30),
            environment={"SNS_TOPIC_ARN": digest_topic.topic_arn},
        )
        digest_topic.grant_publish(digest_fn)

        cleanup_role = iam.Role(
            self,
            "CleanupRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                )
            ],
        )
        cleanup_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "ec2:DescribeVolumes",
                    "ec2:DescribeAddresses",
                    "ec2:DescribeSnapshots",
                    "ec2:DescribeInstances",
                    "ec2:DescribeImages",
                    "ec2:DescribeSecurityGroups",
                    "ec2:CreateSnapshot",
                    "ec2:CreateVolume",
                    "ec2:StartInstances",
                    "ec2:CreateTags",
                    "ec2:DeleteTags",
                    "elasticloadbalancing:DescribeLoadBalancers",
                    "elasticloadbalancing:DescribeTags",
                    "elasticloadbalancing:DescribeTargetGroups",
                    "elasticloadbalancing:AddTags",
                    "elasticloadbalancing:RemoveTags",
                    "rds:DescribeDBInstances",
                    "rds:ListTagsForResource",
                    "rds:AddTagsToResource",
                    "rds:RemoveTagsFromResource",
                    "rds:StartDBInstance",
                ],
                resources=["*"],
            )
        )
        cleanup_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "ec2:DeleteVolume",
                    "ec2:ReleaseAddress",
                    "ec2:DeleteSnapshot",
                    "ec2:StopInstances",
                    "elasticloadbalancing:DeleteLoadBalancer",
                    "rds:StopDBInstance",
                ],
                resources=["*"],
                conditions={
                    "StringNotEquals": {"aws:ResourceTag/wastelens:ignore": "true"},
                },
            )
        )
        cleanup_fn = lambda_.Function(
            self,
            "CleanupFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.cleanup_handler.handler",
            code=code_asset,
            role=cleanup_role,
            memory_size=256,
            timeout=Duration.seconds(60),
            environment={
                "DRY_RUN": dry_run,
                "FINDINGS_TABLE": findings_table.table_name,
            },
        )
        findings_table.grant_write_data(cleanup_fn)

        sweeper_fn = lambda_.Function(
            self,
            "SweeperFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.sweeper_handler.handler",
            code=code_asset,
            role=cleanup_role,
            memory_size=256,
            timeout=Duration.seconds(60),
            environment={
                "DRY_RUN": dry_run,
                "FINDINGS_TABLE": findings_table.table_name,
                "SCANS_TABLE": scans_table.table_name,
            },
        )
        findings_table.grant_read_write_data(sweeper_fn)
        scans_table.grant_read_data(sweeper_fn)

        events.Rule(
            self,
            "DailySweepRule",
            schedule=events.Schedule.rate(Duration.days(1)),
            enabled=enable_schedule,
            targets=[targets.LambdaFunction(sweeper_fn)],
        )

        # 4. Step Functions State Machine
        error_state = sfn.Fail(self, "ScanFailed", cause="Workflow execution failed")

        run_detector = tasks.LambdaInvoke(
            self,
            "RunDetector",
            lambda_function=scan_fn,
            output_path="$.Payload",
        )
        run_detector.add_retry(max_attempts=2, interval=Duration.seconds(2))

        map_detectors = sfn.Map(
            self,
            "MapDetectors",
            items_path="$.detectors",
            item_selector={"detector.$": "$$.Map.Item.Value"},
            result_path="$.results",
            max_concurrency=4,
        )
        map_detectors.item_processor(run_detector)
        map_detectors.add_catch(error_state)

        store_task = tasks.LambdaInvoke(
            self,
            "StoreFindings",
            lambda_function=store_fn,
            output_path="$.Payload",
        )
        store_task.add_retry(max_attempts=2, interval=Duration.seconds(2))
        store_task.add_catch(error_state)

        explain_task = tasks.LambdaInvoke(
            self,
            "ExplainFindings",
            lambda_function=explain_fn,
            output_path="$.Payload",
        )
        explain_task.add_retry(max_attempts=2, interval=Duration.seconds(2))
        explain_task.add_catch(error_state)

        digest_task = tasks.LambdaInvoke(
            self,
            "SendDigest",
            lambda_function=digest_fn,
            output_path="$.Payload",
        )
        digest_task.add_retry(max_attempts=2, interval=Duration.seconds(2))
        digest_task.add_catch(error_state)

        definition = map_detectors.next(store_task).next(explain_task).next(digest_task)
        state_machine = sfn.StateMachine(
            self,
            "WasteLensScanStateMachine",
            definition_body=sfn.DefinitionBody.from_chainable(definition),
            timeout=Duration.minutes(10),
        )

        # 5. EventBridge Daily Schedule (disabled by default)
        events.Rule(
            self,
            "DailyScanRule",
            schedule=events.Schedule.rate(Duration.days(1)),
            enabled=enable_schedule,
            targets=[
                targets.SfnStateMachine(
                    state_machine,
                    input=events.RuleTargetInput.from_object(
                        {
                            "detectors": [
                                "ebs_unattached",
                                "eip_unassociated",
                                "snapshot_orphaned",
                                "ec2_idle",
                                "elb_idle",
                                "rds_idle",
                            ]
                        }
                    ),
                )
            ],
        )

        # 6. Frontend S3 + CloudFront (OAC) — created before API to scope CORS origin
        frontend_bucket = s3.Bucket(
            self,
            "FrontendBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )
        distribution = cloudfront.Distribution(
            self,
            "FrontendDistribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(frontend_bucket),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            ),
            default_root_object="index.html",
            error_responses=[
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_http_status=200,
                    response_page_path="/index.html",
                ),
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=200,
                    response_page_path="/index.html",
                ),
            ],
        )
        frontend_origin = f"https://{distribution.distribution_domain_name}"

        # 7. API Lambda, Cognito + API Gateway (CORS scoped to CloudFront origin)
        api_fn = lambda_.Function(
            self,
            "ApiFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="src.handlers.api_handler.handler",
            code=code_asset,
            memory_size=256,
            timeout=Duration.seconds(30),
            environment={
                "FINDINGS_TABLE": findings_table.table_name,
                "SCANS_TABLE": scans_table.table_name,
                "CLEANUP_FUNCTION_NAME": cleanup_fn.function_name,
                "STATE_MACHINE_ARN": state_machine.state_machine_arn,
                "ALLOWED_ORIGIN": frontend_origin,
            },
        )
        findings_table.grant_read_write_data(api_fn)
        scans_table.grant_read_data(api_fn)
        cleanup_fn.grant_invoke(api_fn)
        state_machine.grant_start_execution(api_fn)

        user_pool = cognito.UserPool(
            self,
            "WasteLensUserPool",
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(email=True),
            removal_policy=RemovalPolicy.DESTROY,
        )
        user_pool_client = user_pool.add_client(
            "WebClient",
            auth_flows=cognito.AuthFlow(user_password=True, user_srp=True),
        )

        authorizer = apigw.CognitoUserPoolsAuthorizer(
            self,
            "CognitoAuthorizer",
            cognito_user_pools=[user_pool],
        )

        api = apigw.RestApi(
            self,
            "WasteLensApi",
            rest_api_name="WasteLens API",
            default_cors_preflight_options=apigw.CorsOptions(
                allow_origins=[frontend_origin],
                allow_methods=["GET", "POST", "OPTIONS"],
                allow_headers=["Authorization", "Content-Type"],
            ),
        )
        cors_headers = {
            "Access-Control-Allow-Origin": f"'{frontend_origin}'",
            "Access-Control-Allow-Headers": "'Authorization,Content-Type'",
        }
        api.add_gateway_response(
            "Default4xx",
            type=apigw.ResponseType.DEFAULT_4_XX,
            response_headers=cors_headers,
        )
        api.add_gateway_response(
            "Default5xx",
            type=apigw.ResponseType.DEFAULT_5_XX,
            response_headers=cors_headers,
        )
        lambda_integration = apigw.LambdaIntegration(api_fn)
        auth_kwargs = {
            "authorizer": authorizer,
            "authorization_type": apigw.AuthorizationType.COGNITO,
        }

        findings_res = api.root.add_resource("findings")
        findings_res.add_method("GET", lambda_integration, **auth_kwargs)
        findings_res.add_resource("bulk").add_method("POST", lambda_integration, **auth_kwargs)
        finding_id_res = findings_res.add_resource("{id}")
        finding_id_res.add_resource("approve").add_method("POST", lambda_integration, **auth_kwargs)
        finding_id_res.add_resource("ignore").add_method("POST", lambda_integration, **auth_kwargs)
        finding_id_res.add_resource("quarantine").add_method(
            "POST", lambda_integration, **auth_kwargs
        )
        finding_id_res.add_resource("restore").add_method(
            "POST", lambda_integration, **auth_kwargs
        )

        scans_res = api.root.add_resource("scans")
        scans_res.add_method("GET", lambda_integration, **auth_kwargs)
        scans_res.add_resource("latest").add_method("GET", lambda_integration, **auth_kwargs)
        scans_res.add_resource("run").add_method("POST", lambda_integration, **auth_kwargs)

        # 8. Outputs
        CfnOutput(self, "ApiUrl", value=api.url)
        CfnOutput(self, "UserPoolId", value=user_pool.user_pool_id)
        CfnOutput(self, "UserPoolClientId", value=user_pool_client.user_pool_client_id)
        CfnOutput(self, "CloudFrontUrl", value=frontend_origin)
        CfnOutput(self, "FrontendBucketName", value=frontend_bucket.bucket_name)
        CfnOutput(self, "CloudFrontDistributionId", value=distribution.distribution_id)
        CfnOutput(self, "StateMachineArn", value=state_machine.state_machine_arn)
