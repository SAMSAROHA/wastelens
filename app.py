#!/usr/bin/env python3
"""CDK app entry point for WasteLens."""
import aws_cdk as cdk

from infra.wastelens_stack import WasteLensStack

app = cdk.App()
WasteLensStack(app, "WasteLensStack")
app.synth()
