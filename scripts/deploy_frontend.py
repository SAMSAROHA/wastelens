"""Build the React frontend, write config.json from CDK outputs, and deploy to S3/CloudFront."""
import argparse
import json
import mimetypes
import subprocess
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"


def get_stack_outputs(stack_name: str, region: str | None) -> dict[str, str]:
    cfn = boto3.client("cloudformation", region_name=region)
    resp = cfn.describe_stacks(StackName=stack_name)
    outputs = resp["Stacks"][0].get("Outputs", [])
    return {o["OutputKey"]: o["OutputValue"] for o in outputs}


def deploy(stack_name: str = "WasteLensStack", region: str | None = None) -> None:
    outputs = get_stack_outputs(stack_name, region)
    config = {
        "apiUrl": outputs["ApiUrl"].rstrip("/"),
        "userPoolId": outputs["UserPoolId"],
        "userPoolClientId": outputs["UserPoolClientId"],
        "dryRun": True,
        "demoMode": False,
    }
    public_dir = FRONTEND_DIR / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    (public_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    subprocess.run(["pnpm", "install"], cwd=FRONTEND_DIR, check=True)
    subprocess.run(["pnpm", "run", "build"], cwd=FRONTEND_DIR, check=True)

    bucket = outputs["FrontendBucketName"]
    dist_dir = FRONTEND_DIR / "dist"
    s3 = boto3.client("s3", region_name=region)
    for file_path in dist_dir.rglob("*"):
        if file_path.is_file():
            key = file_path.relative_to(dist_dir).as_posix()
            ctype, _ = mimetypes.guess_type(str(file_path))
            s3.upload_file(
                str(file_path),
                bucket,
                key,
                ExtraArgs={"ContentType": ctype or "application/octet-stream"},
            )

    cf = boto3.client("cloudfront", region_name=region)
    cf.create_invalidation(
        DistributionId=outputs["CloudFrontDistributionId"],
        InvalidationBatch={
            "Paths": {"Quantity": 1, "Items": ["/*"]},
            "CallerReference": f"wastelens-deploy-{int(time.time())}",
        },
    )
    print(f"Deployed frontend to {outputs['CloudFrontUrl']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy WasteLens frontend.")
    parser.add_argument("--stack-name", default="WasteLensStack")
    parser.add_argument("--region", default=None)
    args = parser.parse_args()
    deploy(stack_name=args.stack_name, region=args.region)


if __name__ == "__main__":
    main()
