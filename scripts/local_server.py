"""Local WasteLens demo server powered by moto (in-memory AWS mock).

Runs all 6 real WasteLens detectors (EBS, EIP, Snapshots, EC2, ELB, RDS),
blast-radius & IaC drift pre-flight checks, deterministic pricing, lifecycle
carry-forward, 7-day quarantine, 1-click restore, expiry sweeper, bulk actions,
and live policy tuning locally — fresh in-memory state on every restart.
AI (Bedrock) is intentionally gated in demo mode.
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

import boto3
from moto import mock_aws

from src.detectors.ebs import find_unattached_volumes
from src.detectors.ec2_idle import find_idle_instances
from src.detectors.eip import find_unassociated_eips
from src.detectors.elb_idle import find_idle_load_balancers
from src.detectors.rds_idle import find_idle_rds_instances
from src.detectors.snapshots import find_old_snapshots
from src.handlers.api_handler import handle_api
from src.handlers.cleanup_handler import cleanup_finding, quarantine_finding, restore_finding
from src.handlers.db import to_dynamodb
from src.handlers.digest_handler import build_digest_message
from src.handlers.store_handler import store_scan
from src.handlers.sweeper_handler import sweep_expired_quarantine

REGION = "us-east-1"
ACCOUNT_ID = "123456789012"
FINDINGS_TABLE = "Findings"
SCANS_TABLE = "Scans"

RISK_BY_TYPE = {
    "ebs_unattached": "low",
    "eip_unassociated": "low",
    "snapshot_orphaned": "medium",
    "elb_idle": "medium",
    "ec2_idle": "high",
    "rds_idle": "high",
}


class LocalWasteLensState:
    """Fresh in-memory moto AWS environment for the local WasteLens demo."""

    def __init__(self) -> None:
        self.mock = mock_aws()
        self.mock.start()
        self.ec2 = boto3.client("ec2", region_name=REGION)
        self.elbv2 = boto3.client("elbv2", region_name=REGION)
        self.rds = boto3.client("rds", region_name=REGION)
        self.cw = boto3.client("cloudwatch", region_name=REGION)
        self.sts = boto3.client("sts", region_name=REGION)
        self.dynamodb = boto3.resource("dynamodb", region_name=REGION)
        self.activity_log: list[dict] = []
        self.last_digest: dict = {"subject": "", "body": ""}
        self.last_pipeline: list[dict] = []
        self.reclaimed_total: float = 0.0
        self.policies: dict = {
            "ec2CpuThreshold": 5.0,
            "snapshotMinAgeDays": 90,
            "ignoreTagKey": "wastelens:ignore",
            "monthlyBudgetCap": 200.0,
            "enabledDetectors": {
                "ebs_unattached": True,
                "eip_unassociated": True,
                "snapshot_orphaned": True,
                "ec2_idle": True,
                "elb_idle": True,
                "rds_idle": True,
            },
        }
        self._seed_counter = 0
        self._vpc_id: str = ""
        self._subnets: list[str] = []

        self._create_tables()
        self._create_network()
        self._seed_scan_history()
        self.seed_resources()
        self.run_scan()

    def _create_tables(self) -> None:
        self.dynamodb.create_table(
            TableName=FINDINGS_TABLE,
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
                {"AttributeName": "findingId", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "findingId-index",
                    "KeySchema": [{"AttributeName": "findingId", "KeyType": "HASH"}],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        self.dynamodb.create_table(
            TableName=SCANS_TABLE,
            KeySchema=[
                {"AttributeName": "accountId", "KeyType": "HASH"},
                {"AttributeName": "scanId", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "accountId", "AttributeType": "S"},
                {"AttributeName": "scanId", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )

    def _create_network(self) -> None:
        self._vpc_id = self.ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
        s1 = self.ec2.create_subnet(
            VpcId=self._vpc_id, CidrBlock="10.0.1.0/24", AvailabilityZone=f"{REGION}a"
        )["Subnet"]["SubnetId"]
        s2 = self.ec2.create_subnet(
            VpcId=self._vpc_id, CidrBlock="10.0.2.0/24", AvailabilityZone=f"{REGION}b"
        )["Subnet"]["SubnetId"]
        self._subnets = [s1, s2]

    def _seed_scan_history(self) -> None:
        """Seed 5 historical scan summaries so Analytics trend charts have context."""
        scans_table = self.dynamodb.Table(SCANS_TABLE)
        now = datetime.now(UTC)
        history = [
            (14, 16, 312.40, 0.0),
            (11, 14, 286.10, 26.30),
            (8, 15, 298.75, 42.80),
            (5, 13, 254.20, 88.50),
            (2, 12, 238.90, 114.20),
        ]
        for days_ago, count, savings, reclaimed in history:
            ts = (now - timedelta(days=days_ago)).isoformat()
            scans_table.put_item(
                Item=to_dynamodb(
                    {
                        "accountId": ACCOUNT_ID,
                        "scanId": f"{ts}#hist{days_ago}",
                        "startedAt": ts,
                        "totalMonthlySavings": savings,
                        "reclaimedMonthlySavings": reclaimed,
                        "findingCount": count,
                    }
                )
            )

    def _log(self, action: str, detail: str, level: str = "info") -> None:
        self.activity_log.insert(
            0,
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "action": action,
                "detail": detail,
                "level": level,
            },
        )
        self.activity_log = self.activity_log[:80]

    def seed_resources(self) -> dict:
        """Seed artificial AWS resources covering ClickOps, IaC, prod, and dependencies."""
        self._seed_counter += 1
        suffix = f"-{self._seed_counter}" if self._seed_counter > 1 else ""

        # 1. Unattached EBS volumes (2 clean dev ClickOps + 1 prod-tagged for typed confirmation)
        vols = [
            (120, "gp3", f"staging-db-old{suffix}", "dev", "data-eng"),
            (80, "gp2", f"ci-runner-cache{suffix}", "dev", "devops-team"),
            (250, "gp3", f"prod-billing-archive{suffix}", "prod", "payments-team"),
        ]
        created_vols = []
        for size, vtype, name, env, owner in vols:
            v = self.ec2.create_volume(
                AvailabilityZone=f"{REGION}a",
                Size=size,
                VolumeType=vtype,
                TagSpecifications=[
                    {
                        "ResourceType": "volume",
                        "Tags": [
                            {"Key": "Name", "Value": name},
                            {"Key": "Env", "Value": env},
                            {"Key": "Owner", "Value": owner},
                        ],
                    }
                ],
            )
            created_vols.append(v["VolumeId"])

        if self._seed_counter == 1:
            # Protected volume skipped by detectors & IAM guard
            self.ec2.create_volume(
                AvailabilityZone=f"{REGION}a",
                Size=500,
                VolumeType="gp3",
                TagSpecifications=[
                    {
                        "ResourceType": "volume",
                        "Tags": [
                            {"Key": "Name", "Value": "prod-dr-protected"},
                            {"Key": "Env", "Value": "prod"},
                            {"Key": "wastelens:ignore", "Value": "true"},
                        ],
                    }
                ],
            )

        # 2. Unassociated Elastic IPs (one allowlisted in a Security Group -> dependency warning)
        created_eips = []
        for idx, (name, env, owner) in enumerate(
            (
                (f"legacy-bastion-ip{suffix}", "staging", "secops"),
                (f"old-nat-eip{suffix}", "dev", "platform-team"),
            )
        ):
            eip = self.ec2.allocate_address(
                Domain="vpc",
                TagSpecifications=[
                    {
                        "ResourceType": "elastic-ip",
                        "Tags": [
                            {"Key": "Name", "Value": name},
                            {"Key": "Env", "Value": env},
                            {"Key": "Owner", "Value": owner},
                        ],
                    }
                ],
            )
            created_eips.append(eip["AllocationId"])
            if idx == 0 and self._seed_counter == 1 and eip.get("PublicIp"):
                sg = self.ec2.create_security_group(
                    GroupName="staging-bastion-allowlist",
                    Description="Allows legacy bastion EIP",
                    VpcId=self._vpc_id,
                )
                self.ec2.authorize_security_group_ingress(
                    GroupId=sg["GroupId"],
                    IpPermissions=[
                        {
                            "IpProtocol": "tcp",
                            "FromPort": 22,
                            "ToPort": 22,
                            "IpRanges": [{"CidrIp": f"{eip['PublicIp']}/32"}],
                        }
                    ],
                )

        # 3. Orphaned snapshots (first one backs an AMI -> blocker dependency!)
        created_snaps = []
        if self._seed_counter == 1:
            img_id = self.ec2.register_image(
                Name="wastelens-golden-ami-2025",
                RootDeviceName="/dev/sda1",
            )["ImageId"]
            img = self.ec2.describe_images(ImageIds=[img_id])["Images"][0]
            ami_snap_id = img["BlockDeviceMappings"][0]["Ebs"]["SnapshotId"]
            self.ec2.create_tags(
                Resources=[ami_snap_id],
                Tags=[
                    {"Key": "Name", "Value": "Golden base AMI backup"},
                    {"Key": "Env", "Value": "staging"},
                    {"Key": "Owner", "Value": "platform-team"},
                ],
            )
            created_snaps.append(ami_snap_id)

        tmp = self.ec2.create_volume(AvailabilityZone=f"{REGION}a", Size=60)
        snap = self.ec2.create_snapshot(
            VolumeId=tmp["VolumeId"],
            Description="Old QA snapshot",
            TagSpecifications=[
                {
                    "ResourceType": "snapshot",
                    "Tags": [
                        {"Key": "Name", "Value": f"Old QA snapshot{suffix}"},
                        {"Key": "Env", "Value": "qa"},
                        {"Key": "Owner", "Value": "qa-team"},
                    ],
                }
            ],
        )
        self.ec2.delete_volume(VolumeId=tmp["VolumeId"])
        created_snaps.append(snap["SnapshotId"])

        # 4. Idle EC2 instances (ideal for Off-Hours Parking, Quarantine, and 1-Click Restore)
        created_instances = []
        now = datetime.now(UTC)
        for itype, name, cpu, env, owner in (
            ("t3.medium", f"dev-sandbox-01{suffix}", 1.2, "dev", "platform-team"),
            ("m5.large", f"forgotten-loadtest{suffix}", 0.6, "staging", "qa-team"),
        ):
            res = self.ec2.run_instances(
                ImageId="ami-12345678",
                MinCount=1,
                MaxCount=1,
                InstanceType=itype,
                TagSpecifications=[
                    {
                        "ResourceType": "instance",
                        "Tags": [
                            {"Key": "Name", "Value": name},
                            {"Key": "Env", "Value": env},
                            {"Key": "Owner", "Value": owner},
                        ],
                    }
                ],
            )
            iid = res["Instances"][0]["InstanceId"]
            created_instances.append(iid)
            self.cw.put_metric_data(
                Namespace="AWS/EC2",
                MetricData=[
                    {
                        "MetricName": "CPUUtilization",
                        "Dimensions": [{"Name": "InstanceId", "Value": iid}],
                        "Timestamp": now - timedelta(days=1),
                        "Value": cpu,
                        "Unit": "Percent",
                    }
                ],
            )

        # 5. Idle Load Balancers (ALB is Terraform-managed + attached to a Target Group!)
        created_lbs = []
        lb1 = self.elbv2.create_load_balancer(
            Name=f"idle-staging-alb{suffix}"[:32],
            Subnets=self._subnets,
            Type="application",
            Tags=[
                {"Key": "ManagedBy", "Value": "terraform"},
                {"Key": "TerraformWorkspace", "Value": "staging-edge"},
                {"Key": "Env", "Value": "staging"},
                {"Key": "Owner", "Value": "edge-team"},
            ],
        )["LoadBalancers"][0]
        created_lbs.append(lb1["LoadBalancerName"])
        if self._seed_counter == 1:
            tg = self.elbv2.create_target_group(
                Name="staging-web-tg",
                Protocol="HTTP",
                Port=80,
                VpcId=self._vpc_id,
            )["TargetGroups"][0]
            self.elbv2.create_listener(
                LoadBalancerArn=lb1["LoadBalancerArn"],
                Protocol="HTTP",
                Port=80,
                DefaultActions=[{"Type": "forward", "TargetGroupArn": tg["TargetGroupArn"]}],
            )

        lb2 = self.elbv2.create_load_balancer(
            Name=f"legacy-internal-nlb{suffix}"[:32],
            Subnets=self._subnets,
            Type="network",
            Tags=[
                {"Key": "Env", "Value": "dev"},
                {"Key": "Owner", "Value": "platform-team"},
            ],
        )["LoadBalancers"][0]
        created_lbs.append(lb2["LoadBalancerName"])

        # 6. Idle RDS instances (first is CDK/CloudFormation-managed, second is ClickOps QA)
        created_dbs = []
        for db_id, db_cls, engine, tags in (
            (
                f"staging-orders-db{suffix}",
                "db.t3.medium",
                "postgres",
                [
                    {"Key": "aws:cloudformation:stack-name", "Value": "OrdersStagingStack"},
                    {"Key": "aws:cdk:path", "Value": "OrdersStagingStack/OrdersDb"},
                    {"Key": "Env", "Value": "staging"},
                    {"Key": "Owner", "Value": "checkout-team"},
                ],
            ),
            (
                f"qa-analytics-db{suffix}",
                "db.t3.small",
                "mysql",
                [
                    {"Key": "Env", "Value": "qa"},
                    {"Key": "Owner", "Value": "data-eng"},
                ],
            ),
        ):
            self.rds.create_db_instance(
                DBInstanceIdentifier=db_id,
                DBInstanceClass=db_cls,
                Engine=engine,
                MasterUsername="admin",
                MasterUserPassword="password123",
                Tags=tags,
            )
            created_dbs.append(db_id)

        self._log(
            "SEED",
            f"Seeded {len(created_vols)} EBS, {len(created_eips)} EIPs, "
            f"{len(created_snaps)} snapshots, {len(created_instances)} EC2, "
            f"{len(created_lbs)} ELB, {len(created_dbs)} RDS (ClickOps + Terraform + CDK)",
        )
        return {
            "volumes": created_vols,
            "eips": created_eips,
            "snapshots": created_snaps,
            "instances": created_instances,
            "loadBalancers": created_lbs,
            "rdsInstances": created_dbs,
        }

    def run_scan(self) -> dict:
        """Execute all enabled detectors + pre-flight checks -> store -> skip AI -> digest."""
        future_now = datetime.now(UTC) + timedelta(days=120)
        pipeline: list[dict] = []

        t0 = time.perf_counter()
        enabled = self.policies.get("enabledDetectors", {})
        cpu_thresh = float(self.policies.get("ec2CpuThreshold", 5.0))
        snap_age = int(self.policies.get("snapshotMinAgeDays", 90))
        all_runs = [
            ("ebs_unattached", lambda: find_unattached_volumes(ec2=self.ec2)),
            ("eip_unassociated", lambda: find_unassociated_eips(ec2=self.ec2)),
            (
                "snapshot_orphaned",
                lambda: find_old_snapshots(
                    ec2=self.ec2, sts=self.sts, min_age_days=snap_age, now=future_now
                ),
            ),
            (
                "ec2_idle",
                lambda: find_idle_instances(
                    ec2=self.ec2, cloudwatch=self.cw, cpu_threshold=cpu_thresh
                ),
            ),
            ("elb_idle", lambda: find_idle_load_balancers(elbv2=self.elbv2, cloudwatch=self.cw)),
            ("rds_idle", lambda: find_idle_rds_instances(rds=self.rds, cloudwatch=self.cw)),
        ]
        detector_runs = [fn for name, fn in all_runs if enabled.get(name, True)]
        findings: list[dict] = []
        if detector_runs:
            with ThreadPoolExecutor(max_workers=len(detector_runs)) as pool:
                for batch in pool.map(lambda fn: fn(), detector_runs):
                    findings.extend(batch)
        det_ms = round((time.perf_counter() - t0) * 1000)
        pipeline.append(
            {
                "id": "detectors",
                "label": f"Parallel Detectors ({len(detector_runs)})",
                "status": "completed",
                "durationMs": det_ms,
                "detail": (
                    f"Scanned {len(detector_runs)} services with blast-radius & IaC pre-flight"
                ),
            }
        )

        t1 = time.perf_counter()
        stored = store_scan(
            findings=findings,
            dynamodb=self.dynamodb,
            sts=self.sts,
            findings_table_name=FINDINGS_TABLE,
            scans_table_name=SCANS_TABLE,
            account_id=ACCOUNT_ID,
        )
        findings_table = self.dynamodb.Table(FINDINGS_TABLE)
        for item in stored["findings"]:
            risk = RISK_BY_TYPE.get(item["type"], "medium")
            item["riskLevel"] = risk
            item["aiStatus"] = "restricted_demo"
            findings_table.update_item(
                Key={"pk": item["pk"], "sk": item["sk"]},
                UpdateExpression="SET riskLevel = :r, aiStatus = :a",
                ExpressionAttributeValues={":r": risk, ":a": "restricted_demo"},
            )
        scans_table = self.dynamodb.Table(SCANS_TABLE)
        scans_table.update_item(
            Key={"accountId": ACCOUNT_ID, "scanId": stored["scanId"]},
            UpdateExpression="SET reclaimedMonthlySavings = :rc",
            ExpressionAttributeValues={":rc": to_dynamodb(round(self.reclaimed_total, 2))},
        )
        store_ms = round((time.perf_counter() - t1) * 1000)
        pipeline.append(
            {
                "id": "pricing_store",
                "label": "Pricing & Lifecycle Store",
                "status": "completed",
                "durationMs": store_ms,
                "detail": (
                    f"Saved ${stored['totalMonthlySavings']:.2f}/mo open "
                    f"({stored['findingCount']} open)"
                ),
            }
        )

        pipeline.append(
            {
                "id": "bedrock_ai",
                "label": "Amazon Bedrock AI",
                "status": "restricted",
                "durationMs": 0,
                "detail": "Skipped in local demo — requires AWS account with Bedrock access",
            }
        )

        t2 = time.perf_counter()
        subject, body = build_digest_message(stored)
        self.last_digest = {"subject": subject, "body": body}
        dig_ms = round((time.perf_counter() - t2) * 1000)
        pipeline.append(
            {
                "id": "sns_digest",
                "label": "SNS Email Digest",
                "status": "completed",
                "durationMs": dig_ms,
                "detail": "Digest composed and ready for preview",
            }
        )

        self.last_pipeline = pipeline
        self._log(
            "SCAN",
            f"Scan complete across {len(detector_runs)} detectors: "
            f"{stored['findingCount']} open (${stored['totalMonthlySavings']:.2f}/mo)",
        )
        return {**stored, "pipeline": pipeline}

    def _get_finding_by_id(self, finding_id: str) -> dict | None:
        resp = handle_api(
            {"httpMethod": "GET", "path": "/findings"},
            dynamodb=self.dynamodb,
            findings_table_name=FINDINGS_TABLE,
            scans_table_name=SCANS_TABLE,
        )
        items = json.loads(resp["body"]).get("findings", [])
        return next((f for f in items if f.get("findingId") == finding_id), None)

    def _sync_reclaimed(self, scan_id: str | None) -> None:
        if scan_id:
            self.dynamodb.Table(SCANS_TABLE).update_item(
                Key={"accountId": ACCOUNT_ID, "scanId": scan_id},
                UpdateExpression="SET reclaimedMonthlySavings = :rc",
                ExpressionAttributeValues={":rc": to_dynamodb(round(self.reclaimed_total, 2))},
            )

    def approve_and_cleanup(self, finding_id: str, dry_run: bool) -> dict:
        """Preview dry-run without mutating status, or run two-phase guarded live cleanup."""
        finding = self._get_finding_by_id(finding_id)
        if not finding:
            return {"statusCode": 404, "body": {"error": f"Finding {finding_id} not found"}}

        if dry_run:
            cleanup_res = cleanup_finding(
                {**finding, "status": "approved", "dryRun": True},
                ec2=self.ec2,
                elbv2=self.elbv2,
                rds=self.rds,
                dynamodb=self.dynamodb,
                findings_table_name=FINDINGS_TABLE,
            )
            self._log(
                "DRY-RUN",
                f"Dry-run for {finding['resourceId']}: would run {cleanup_res.get('wouldDo')}",
                level="warn",
            )
            return {"statusCode": 200, "body": {"finding": finding, "cleanup": cleanup_res}}

        cleanup_res = cleanup_finding(
            {**finding, "status": "approved", "dryRun": False},
            ec2=self.ec2,
            elbv2=self.elbv2,
            rds=self.rds,
            dynamodb=self.dynamodb,
            findings_table_name=FINDINGS_TABLE,
        )

        if cleanup_res.get("action") == "blocked":
            self._log(
                "BLOCKED",
                f"Guardrail blocked {finding['resourceId']}: {cleanup_res.get('reason')}",
                level="warn",
            )
            return {"statusCode": 200, "body": {"finding": finding, "cleanup": cleanup_res}}

        if cleanup_res.get("action") == "cleaned":
            finding["status"] = "cleaned"
            if cleanup_res.get("snapshotId"):
                finding["snapshotId"] = cleanup_res["snapshotId"]
            self.reclaimed_total += float(finding.get("monthlyCost", 0))
            self._sync_reclaimed(finding.get("scanId"))
            extra = (
                f" (safety snapshot {cleanup_res['snapshotId']})"
                if cleanup_res.get("snapshotId")
                else ""
            )
            self._log(
                "CLEANED",
                f"Cleaned {finding['type']} {finding['resourceId']}{extra}",
                level="success",
            )
        else:
            self._log(
                "SKIPPED",
                f"Skipped {finding['resourceId']}: {cleanup_res.get('reason')}",
                level="warn",
            )

        return {"statusCode": 200, "body": {"finding": finding, "cleanup": cleanup_res}}

    def quarantine(self, finding_id: str) -> dict:
        finding = self._get_finding_by_id(finding_id)
        if not finding:
            return {"statusCode": 404, "body": {"error": f"Finding {finding_id} not found"}}

        res = quarantine_finding(
            finding,
            ec2=self.ec2,
            elbv2=self.elbv2,
            rds=self.rds,
            dynamodb=self.dynamodb,
            findings_table_name=FINDINGS_TABLE,
        )
        if res.get("action") == "quarantined":
            finding["status"] = "quarantined"
            finding["quarantineUntil"] = res["quarantineUntil"]
            extra = f" · snapshot {res['snapshotId']}" if res.get("snapshotId") else ""
            self._log(
                "QUARANTINED",
                f"Quarantined {finding['resourceId']} for 7 days{extra}",
                level="warn",
            )
        return {"statusCode": 200, "body": {"finding": finding, "result": res}}

    def restore(self, finding_id: str) -> dict:
        finding = self._get_finding_by_id(finding_id)
        if not finding:
            return {"statusCode": 404, "body": {"error": f"Finding {finding_id} not found"}}

        was_cleaned = finding.get("status") == "cleaned"
        res = restore_finding(
            finding,
            ec2=self.ec2,
            elbv2=self.elbv2,
            rds=self.rds,
            dynamodb=self.dynamodb,
            findings_table_name=FINDINGS_TABLE,
        )
        if res.get("action") == "restored":
            finding["status"] = res.get("newStatus", "open")
            if was_cleaned:
                self.reclaimed_total = max(
                    0.0, self.reclaimed_total - float(finding.get("monthlyCost", 0))
                )
                self._sync_reclaimed(finding.get("scanId"))
            detail = f"Restored {finding['resourceId']}"
            if res.get("restoredVolumeId"):
                detail += f" -> new volume {res['restoredVolumeId']} from {res['fromSnapshotId']}"
            elif res.get("startedInstanceId"):
                detail += " (EC2 instance started)"
            elif res.get("startedDbInstanceId"):
                detail += " (RDS database started)"
            self._log("RESTORED", detail, level="success")
        elif res.get("action") == "irreversible":
            self._log("IRREVERSIBLE", f"Cannot restore {finding['resourceId']}", level="warn")
        return {"statusCode": 200, "body": {"finding": finding, "result": res}}

    def sweep_quarantine(self, dry_run: bool, fast_forward_days: int = 0) -> dict:
        now_dt = datetime.now(UTC) + timedelta(days=fast_forward_days)
        res = sweep_expired_quarantine(
            dynamodb=self.dynamodb,
            ec2=self.ec2,
            elbv2=self.elbv2,
            rds=self.rds,
            findings_table_name=FINDINGS_TABLE,
            scans_table_name=SCANS_TABLE,
            dry_run=dry_run,
            now=now_dt,
        )
        self._log(
            "SWEEPER",
            f"Quarantine sweep (+{fast_forward_days}d, dryRun={dry_run}): "
            f"{res['expiredCount']} expired item(s) processed",
            level="success" if not dry_run else "warn",
        )
        return res

    def bulk_action(self, finding_ids: list[str], action: str, dry_run: bool) -> dict:
        results = []
        for fid in finding_ids:
            if action == "approve":
                results.append(self.approve_and_cleanup(fid, dry_run=dry_run)["body"])
            elif action == "quarantine":
                results.append(self.quarantine(fid)["body"])
            else:
                resp = handle_api(
                    {"httpMethod": "POST", "path": f"/findings/{fid}/ignore"},
                    dynamodb=self.dynamodb,
                    findings_table_name=FINDINGS_TABLE,
                    scans_table_name=SCANS_TABLE,
                )
                results.append(json.loads(resp["body"]))
        if action == "ignore":
            self._log("BULK-IGNORE", f"Ignored {len(finding_ids)} findings")
        return {"statusCode": 200, "body": {"results": results, "processed": len(results)}}


def make_handler(state: LocalWasteLensState):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, body: dict | list) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization,Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_OPTIONS(self) -> None:  # noqa: N802
            self._send_json(200, {"ok": True})

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path.rstrip("/")
            if path == "/health":
                self._send_json(200, {"status": "ok", "mode": "local-moto"})
                return
            if path == "/activity":
                self._send_json(200, {"events": state.activity_log})
                return
            if path == "/digest":
                self._send_json(200, state.last_digest)
                return
            if path == "/pipeline/latest":
                self._send_json(200, {"steps": state.last_pipeline})
                return
            if path == "/policies":
                self._send_json(200, state.policies)
                return

            resp = handle_api(
                {"httpMethod": "GET", "path": path},
                dynamodb=state.dynamodb,
                findings_table_name=FINDINGS_TABLE,
                scans_table_name=SCANS_TABLE,
            )
            self._send_json(resp["statusCode"], json.loads(resp["body"]))

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path.rstrip("/")
            body = self._read_json_body()

            if path == "/scans/run":
                self._send_json(200, state.run_scan())
                return

            if path == "/quarantine/sweep":
                dry_run = bool(body.get("dryRun", True))
                ff_days = int(body.get("fastForwardDays", 0))
                res = state.sweep_quarantine(dry_run=dry_run, fast_forward_days=ff_days)
                self._send_json(200, res)
                return

            if path == "/policies":
                if "ec2CpuThreshold" in body:
                    state.policies["ec2CpuThreshold"] = max(
                        0.5, min(90.0, float(body["ec2CpuThreshold"]))
                    )
                if "snapshotMinAgeDays" in body:
                    state.policies["snapshotMinAgeDays"] = max(
                        1, min(365, int(body["snapshotMinAgeDays"]))
                    )
                if isinstance(body.get("enabledDetectors"), dict):
                    state.policies["enabledDetectors"].update(
                        {str(k): bool(v) for k, v in body["enabledDetectors"].items()}
                    )
                state._log(
                    "POLICY",
                    f"Updated scan policy: CPU<{state.policies['ec2CpuThreshold']}%, "
                    f"Snap>{state.policies['snapshotMinAgeDays']}d",
                )
                scan = state.run_scan() if body.get("rescan") else None
                self._send_json(200, {"policies": state.policies, "scan": scan})
                return

            if path == "/demo/seed":
                seeded = state.seed_resources()
                scan = state.run_scan()
                self._send_json(200, {"seeded": seeded, "scan": scan})
                return

            if path == "/ai/analyze":
                self._send_json(
                    403,
                    {
                        "error": (
                            "Access restricted in local demo mode. "
                            "Live Amazon Bedrock AI analysis requires an active AWS account "
                            "with Bedrock model access (deploy via `cdk deploy`)."
                        )
                    },
                )
                return

            if path == "/findings/bulk":
                fids = body.get("findingIds") or []
                action = body.get("action")
                dry_run = bool(body.get("dryRun", True))
                if action not in ("approve", "ignore", "quarantine") or not isinstance(fids, list):
                    self._send_json(400, {"error": "Invalid bulk request"})
                    return
                res = state.bulk_action([str(x) for x in fids], action, dry_run)
                self._send_json(res["statusCode"], res["body"])
                return

            parts = [p for p in path.split("/") if p]
            if len(parts) == 3 and parts[0] == "findings":
                finding_id = unquote(parts[1])
                action = parts[2]
                if action == "approve":
                    dry_run = bool(body.get("dryRun", True))
                    res = state.approve_and_cleanup(finding_id, dry_run=dry_run)
                    self._send_json(res["statusCode"], res["body"])
                    return
                if action == "quarantine":
                    res = state.quarantine(finding_id)
                    self._send_json(res["statusCode"], res["body"])
                    return
                if action == "restore":
                    res = state.restore(finding_id)
                    self._send_json(res["statusCode"], res["body"])
                    return

            resp = handle_api(
                {"httpMethod": "POST", "path": path},
                dynamodb=state.dynamodb,
                findings_table_name=FINDINGS_TABLE,
                scans_table_name=SCANS_TABLE,
            )
            if resp["statusCode"] == 200 and len(parts) == 3 and parts[2] == "ignore":
                state._log("IGNORED", f"Marked finding {unquote(parts[1])} as ignored")
            self._send_json(resp["statusCode"], json.loads(resp["body"]))

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            print(f"[WasteLens Local API] {self.address_string()} - {format % args}")

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Run WasteLens local moto-backed demo server.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    state = LocalWasteLensState()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(state))
    print(f"WasteLens Local API running at http://127.0.0.1:{args.port} (moto AWS mock)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.mock.stop()


if __name__ == "__main__":
    main()
