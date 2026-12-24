<div align="center">

# WasteLens

### Serverless AWS FinOps & Idle-Resource Remediation Platform

*Detect forgotten cloud resources, calculate deterministic monthly savings, and remediate safely with dry-run defaults and automated safety snapshots.*

[![CI](https://github.com/SAMSAROHA/wastelens/actions/workflows/ci.yml/badge.svg)](https://github.com/SAMSAROHA/wastelens/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![AWS CDK](https://img.shields.io/badge/AWS%20CDK-v2-FF9900?logo=amazonaws&logoColor=white)](https://aws.amazon.com/cdk/)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5%2F6-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](LICENSE)

[Architecture](#architecture) · [How It Works](#how-remediation-works) · [Detectors](#supported-aws-detectors) · [Offline Demo](#1-run-the-offline-interactive-demo) · [Deploy to AWS](#2-deploy-to-aws)

</div>

---

## Why WasteLens?

Companies routinely lose **10–30% of their AWS bill** to small, forgotten resources—unattached EBS volumes, unassociated Elastic IPs, orphaned snapshots, idle dev EC2 instances, unused load balancers, and zero-connection RDS databases. Standard tools (Trusted Advisor, Compute Optimizer, Vantage) stop at listing waste, so **80% of findings sit untouched** due to fear of breaking production, causing Terraform/CDK drift, or losing data permanently.

**WasteLens** solves that gap with a **safe, reversible, IaC-aware remediation engine**:
- **Blast-Radius & IaC Drift Pre-Flight:** Detects **ClickOps vs. Terraform / CDK / CloudFormation** origins and runs live reverse-dependency checks (AMI references, Target Groups, Security Group CIDRs)—refusing blind API deletion on IaC-managed or blocked resources and generating exact IaC removal snippets instead.
- **7-Day Quarantine + Expiry Sweeper + 1-Click Restore:** Stage resources in a 7-day grace period (`wastelens:quarantined-until`), auto-sweep expired items via `SweeperFn`, or roll back in one click (recreate EBS volumes from safety snapshots or restart stopped EC2/RDS).
- **Multi-Signal Confidence Score (0–99) & Off-Hours Parking Simulator:** Transparent deterministic confidence breakdown plus a 3-preset EventBridge Scheduler parking calculator (up to **73% savings** without deleting dev/staging compute).
- **Rescan-Safe Finding Lifecycle:** Ignored, quarantined, and restorable findings carry forward across rescans automatically.

### Finding Lifecycle

```mermaid
stateDiagram-v2
    [*] --> open
    open --> ignored
    open --> quarantined: 7-day grace period
    open --> cleaned: two-phase pre-flight pass
    quarantined --> cleaned: SweeperFn / manual
    quarantined --> open: 1-click restore
    cleaned --> restored: EBS recreate from snapshot
    ignored --> open: un-ignore
```

---

## Architecture

```mermaid
flowchart TB
    subgraph Trigger["Scheduled or On-Demand Trigger"]
        EB["EventBridge Daily Rule<br/>(Optional Schedule)"]
        UI_RUN["Dashboard: Run Scan<br/>(POST /scans/run)"]
    end

    subgraph Orchestration["AWS Step Functions State Machine"]
        MAP["Parallel Map<br/>(6 AWS Detectors)"]
        STORE["Store Lambda<br/>(Deterministic Pricing)"]
        EXPLAIN["Explain Lambda<br/>(Amazon Bedrock)"]
        DIGEST["Digest Lambda<br/>(SNS Summary)"]
        MAP --> STORE --> EXPLAIN --> DIGEST
    end

    subgraph TargetAWS["Target AWS Account (Read-Only ScannerRole)"]
        EC2["EC2 / EBS / EIP / Snapshots"]
        CW["CloudWatch Metrics"]
        ELB["ALB / NLB"]
        RDS["RDS Databases"]
    end

    subgraph DataAndNotify["Storage & Alerts"]
        DDB[("DynamoDB<br/>Findings & Scans")]
        BR["Amazon Bedrock<br/>(Claude)"]
        SNS["SNS Email Digest"]
    end

    subgraph WebApp["Enterprise FinOps Console"]
        CF["CloudFront + S3 (OAC)<br/>React 19 + shadcn/ui"]
        COG["Amazon Cognito<br/>(JWT Authorizer)"]
        APIGW["API Gateway REST API<br/>(CloudFront-Scoped CORS)"]
        APIFN["API Lambda"]
        CLEAN["Cleanup Lambda<br/>(Dry-Run + Safety Snapshot)"]
    end

    EB --> MAP
    UI_RUN --> MAP
    MAP -. "Describe* / GetMetricStatistics" .-> EC2 & CW & ELB & RDS
    STORE --> DDB
    EXPLAIN --> BR
    EXPLAIN --> DDB
    DIGEST --> SNS

    CF --> COG
    CF --> APIGW
    APIGW --> APIFN
    APIFN --> DDB
    APIFN --> UI_RUN
    APIFN --> CLEAN
    CLEAN -. "IAM Tag Guard:<br/>wastelens:ignore != true" .-> EC2 & ELB & RDS
    CLEAN --> DDB
```

> For a deep dive into IAM role boundaries, DynamoDB access patterns, and design trade-offs, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## How Remediation Works

Every destructive action is gated behind **human approval**, **dry-run defaults**, **safety snapshots**, and an **IAM tag condition** (`aws:ResourceTag/wastelens:ignore != true`).

```mermaid
sequenceDiagram
    actor Eng as Engineer
    participant UI as WasteLens Console (CloudFront)
    participant API as API Gateway + Cognito
    participant DDB as DynamoDB (Findings)
    participant CL as Cleanup Lambda (CleanupRole)
    participant AWS as AWS Resources

    Eng->>UI: Click "Preview" or "Remediate"
    UI->>API: POST /findings/{id}/approve (JWT)
    API->>DDB: Verify finding & mark approved
    API->>CL: Invoke CleanupFn
    CL->>AWS: Check wastelens:ignore=true tag
    alt DRY_RUN = true (Default)
        CL-->>API: Return planned steps (no mutation)
        API-->>UI: Show dry-run preview & log event
    else DRY_RUN = false (Live Remediation)
        CL->>AWS: Create EBS safety snapshot (if volume)
        CL->>AWS: Delete / Release / Stop resource
        CL->>DDB: Update status = "cleaned"
        CL-->>API: Return snapshotId & confirmation
        API-->>UI: Update savings counter & audit log
    end
```

---

## Supported AWS Detectors

| Service | Detector ID | Detection Signal | Pricing Basis (`src/pricing.py`) | Safe Remediation |
|---|---|---|---|---|
| **EBS Volumes** | `ebs_unattached` | Volume status = `available` | \$0.08/GB-mo (`gp3`), \$0.10 (`gp2`) | Safety snapshot → Delete volume |
| **Elastic IPs** | `eip_unassociated` | Allocated with no `AssociationId` | \$3.65/mo (`$0.005/hr × 730h`) | Release Elastic IP |
| **Snapshots** | `snapshot_orphaned` | Age > 90 days & source volume deleted | \$0.05/GB-mo | Delete snapshot |
| **EC2 Instances** | `ec2_idle` | Running & avg CPU < 5% (7d CloudWatch) | On-demand hourly × 730h | Tag timestamp → Stop instance |
| **Load Balancers** | `elb_idle` | 0 requests / active flows (7d CloudWatch) | \$16.43/mo fixed LCU baseline | Delete ALB/NLB |
| **RDS Databases** | `rds_idle` | Available & 0 `DatabaseConnections` (7d) | Instance class hourly × 730h | Stop DB instance |

---

## Dual-Mode Execution: Offline Demo vs. Production AWS

| Capability | Offline Interactive Demo (`local_server.py`) | Production AWS (`cdk deploy`) |
|---|---|---|
| **AWS Backend** | In-memory `moto` AWS mock (fresh slate each restart) | Live AWS Account (EC2, CW, ELBv2, RDS, DDB, SNS) |
| **Detectors & Pricing** | All 6 real Python detectors run in parallel | Step Functions `Map` invoking `ScanFn` |
| **Remediation & Snapshots** | Real `cleanup_handler.py` (Dry-Run + Live Moto cleanup) | Isolated `CleanupRole` with IAM tag guard |
| **Amazon Bedrock AI** | Intentionally gated (RBAC access notice) | Live Claude explanations + deterministic fallback |
| **Auth & Hosting** | Local sandbox mode (no login needed) | Cognito User Pool JWT + S3/CloudFront (OAC) |

---

## Quickstart

### 1. Run the Offline Interactive Demo (No AWS Account Required)

```bash
# 1. Create Python virtual environment and install dependencies
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt

# 2. Terminal 1 — Start the local moto-backed API (seeds all 6 AWS services + scan history)
python -m scripts.local_server --port 8000

# 3. Terminal 2 — Start the React FinOps Console
cd frontend && pnpm install && pnpm dev
```

Open **http://localhost:5173** to explore:
- **Findings Console:** Inline Recharts sparkline, interactive category filter bar, segmented status tabs, proportional cost bars, bulk actions, CSV/JSON export, and copyable AWS CLI commands.
- **Analytics:** 14-day Monthly Waste vs. Reclaimed Savings area chart, per-service bar chart, and scan history table.
- **Audit Log:** Filterable timeline of scans, dry-run previews, safety snapshots, and remediations.

### 2. Deploy to AWS

**Prerequisites:** Python 3.11+, Node.js 20+, `pnpm`, AWS CLI configured (`cdk bootstrap` run), and Amazon Bedrock model access enabled.

```bash
# Deploy the full serverless stack
cdk deploy -c alert_email=you@example.com

# Build frontend, inject stack outputs into config.json, upload to S3 & invalidate CloudFront
python scripts/deploy_frontend.py
```

Optional CDK context flags:
- `-c dry_run=false` — enable live remediation (defaults to `true`)
- `-c enable_schedule=true` — enable the daily EventBridge scan rule (defaults to `false`)
- `-c model_id=<bedrock-model-id>` — override the Bedrock model ID

### 3. Seed & Teardown Test Waste in AWS

> **Cost Warning:** `seed_waste.py` provisions real AWS resources (small `gp3` volumes, Elastic IPs, snapshot, `t3.nano` EC2). Always run `teardown.py` when finished.

```bash
python scripts/seed_waste.py
# Trigger a scan from the dashboard or Step Functions console
python scripts/teardown.py
```

### 4. Tests, Linting & Stack Verification

```bash
ruff check .
pytest -v
cdk synth
cd frontend && pnpm run lint && pnpm run build
```

### Full AWS Teardown

```bash
python scripts/teardown.py
cdk destroy
```

---

## Repository Structure

```text
wastelens/
├── app.py                        # AWS CDK application entry point
├── infra/wastelens_stack.py      # Full serverless CDK stack (DDB, IAM, SFN, API, Cognito, CF)
├── src/
│   ├── detectors/                # 6 pure Python detectors (ebs, eip, snapshots, ec2, elb, rds)
│   ├── handlers/                 # Lambda handlers (scan, store, explain, digest, api, cleanup)
│   ├── pricing.py                # Deterministic monthly USD pricing engine
│   └── prompts.py                # Bedrock prompt templates + fallback explanations
├── frontend/                     # React 19 + TypeScript + Tailwind v4 + shadcn/ui + Recharts
├── scripts/
│   ├── local_server.py           # Offline moto-backed interactive demo server
│   ├── seed_waste.py             # Provision tagged AWS demo waste
│   ├── teardown.py               # Delete all wastelens:demo=true resources
│   └── deploy_frontend.py        # Build, configure, upload to S3 & invalidate CloudFront
├── tests/                        # 24 pytest + moto unit tests & CDK assertions
├── docs/
│   ├── ARCHITECTURE.md           # Deep-dive design decisions, IAM & DynamoDB schema
│   ├── PLAN.md                   # Original 5-day build plan
│   └── RESUME.md                 # Resume bullet points & 60-second demo script
└── .github/workflows/ci.yml      # GitHub Actions CI (ruff, pytest, cdk synth, frontend build)
```

---

## Estimated AWS Running Cost

When idle (on-demand DynamoDB, Lambda free tier, S3 + CloudFront free tier, schedule disabled by default): **< \$1/month**, excluding any demo EC2/EIP resources you intentionally seed.

## License

MIT — see [LICENSE](LICENSE).
