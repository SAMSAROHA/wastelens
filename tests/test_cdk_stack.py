import aws_cdk as cdk
from aws_cdk.assertions import Match, Template

from infra.wastelens_stack import WasteLensStack


def test_wastelens_stack_synthesizes():
    app = cdk.App()
    stack = WasteLensStack(app, "TestWasteLensStack")
    template = Template.from_stack(stack)

    template.resource_count_is("AWS::DynamoDB::Table", 2)
    template.resource_count_is("AWS::StepFunctions::StateMachine", 1)
    template.resource_count_is("AWS::Cognito::UserPool", 1)
    template.resource_count_is("AWS::ApiGateway::RestApi", 1)
    template.resource_count_is("AWS::CloudFront::Distribution", 1)

    template.has_resource_properties(
        "AWS::IAM::Policy",
        {
            "PolicyDocument": {
                "Statement": Match.array_with(
                    [
                        Match.object_like(
                            {
                                "Condition": {
                                    "StringNotEquals": {
                                        "aws:ResourceTag/wastelens:ignore": "true"
                                    }
                                }
                            }
                        )
                    ]
                )
            }
        },
    )
