# WasteLens

**See the small leaks in your AWS bill, and plug them.**

WasteLens is a serverless AWS FinOps platform that scans an account across 6 AWS services, calculates deterministic monthly savings, explains findings in plain English using Amazon Bedrock, and lets engineers preview or approve safe, dry-run-first remediations from a Cognito-protected React + shadcn/ui dashboard.

It runs **both** as a full offline interactive demo (backed by `moto`'s in-memory AWS mock—no AWS account required) and as a production serverless AWS stack via `cdk deploy`.

## Problem
Idle and forgotten AWS resources—unattached EBS volumes, unassociated Elastic IPs, orphaned snapshots, low-CPU EC2 instances, unused load balancers, and idle RDS databases—quietly add 10–30% to cloud bills. Each leak is small enough that nobody owns it.

## Architecture

```mermaid
flowchart LR
  EB[EventBridge Daily Rule] --> SF[Step Functions State Machine]
  SF -->|Parallel Map| D[Detector Lambdas x6]
  D -->|Read-Only IAM Role| AWS[(AWS Account)]
  D --> ST[Store Lambda]
  ST --> DDB[(DynamoDB: Findings & Scans)]
  ST --> EX[Explain Lambda]
  EX -->|InvokeModel| BR[Amazon Bedrock]
  EX --> DDB
  EX --> DG[Digest Lambda]
  DG --> SNS[SNS Email Digest]
  UI[S3 + CloudFront React UI] -->|Cognito JWT| API[API Gateway + API Lambda]
  API --> DDB
  API -->|Approve / Bulk| CL[Cleanup Lambda: Dry-Run / Snapshot + Remediate]
  API -->|POST /scans/run| SF
```

## Detectors (6 Core AWS Services)
| Service | Detector | Signal | Remediation |
|---|---|---|---|
| **EBS** | `ebs_unattached` | Volume status = `available` | Safety snapshot → Delete volume |
| **Elastic IP** | `eip_unassociated` | No `AssociationId` | Release Elastic IP |
| **Snapshots** | `snapshot_orphaned` | Age > 90 days & source volume deleted | Delete snapshot |
| **EC2** | `ec2_idle` | Running & avg CPU < 5% over 7 days | Tag timestamp → Stop instance |
| **ALB / NLB** | `elb_idle` | 0 requests / active flows over 7 days | Delete load balancer |
| **RDS** | `rds_idle` | Available & 0 `DatabaseConnections` over 7 days | Stop DB instance |

## Key Engineering & Security Decisions
- **Deterministic cost math (`src/pricing.py`):** LLMs hallucinate numbers. All dollar estimates are computed deterministically in Python; Bedrock is scoped strictly to plain-English explanations and risk ratings (and gated in local demo mode).
- **Least-privilege IAM + defense-in-depth tag guard:** `ScannerRole` is strictly read-only. `CleanupRole` is isolated and enforces `StringNotEquals: {"aws:ResourceTag/wastelens:ignore": "true"}` directly in IAM on all destructive actions.
- **Dry-run by default:** `DRY_RUN=true` on `CleanupFn` by default; EBS cleanup always creates a safety snapshot before deleting.
- **Scoped CORS & Cognito auth:** API Gateway uses a Cognito User Pool authorizer and scopes CORS headers (including 4XX/5XX Gateway Responses) to the CloudFront origin.
- **Enterprise FinOps UI:** Built with Vite, React 19, TypeScript, Tailwind CSS v4, shadcn/ui, TanStack Table/Router/Query, and Recharts (inline sparklines, cost trajectory charts, bulk actions, CSV/JSON export, copyable AWS CLI commands, and audit log).

## Project Layout
- `infra/` — AWS CDK (Python) stack (`WasteLensStack`)
- `src/detectors/` — Pure detector functions (`ebs.py`, `eip.py`, `snapshots.py`, `ec2_idle.py`, `elb_idle.py`, `rds_idle.py`)
- `src/handlers/` — Lambda handlers (`scan`, `store`, `explain`, `digest`, `api`, `cleanup`)
- `src/pricing.py` — Deterministic monthly USD cost lookups
- `src/prompts.py` — Bedrock prompt templates & fallback explanations
- `frontend/` — React + TypeScript + shadcn/ui FinOps console
- `scripts/` — `local_server.py` (moto demo), `seed_waste.py`, `teardown.py`, `deploy_frontend.py`
- `tests/` — 24 `pytest` + `moto` unit tests + CDK assertions

## Quickstart

### 1. Local Interactive Demo (Offline — No AWS Account Required)
Runs all 6 real Python detectors, deterministic pricing, DynamoDB storage, bulk remediation, SNS digest preview, and historical scan analytics against `moto`'s in-memory AWS mock:

```bash
# Setup Python environment
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt

# Terminal 1: Start local moto-backed API (fresh seeded state on each launch)
python -m scripts.local_server --port 8000

# Terminal 2: Start React dashboard
cd frontend && pnpm install && pnpm dev
```
Open **http://localhost:5173** to inspect findings, toggle **Dry-Run** vs. **Live Cleanup**, run bulk actions, export CSV/JSON, view Recharts analytics, and inspect the audit log.

### 2. Tests, Linting & CDK Synth
```bash
ruff check .
pytest -v
cdk synth
cd frontend && pnpm run lint && pnpm run build
```

### 3. Deploy to AWS
Prerequisites: AWS CLI configured, `cdk bootstrap` completed, and Bedrock model access enabled.

```bash
cdk deploy -c alert_email=you@example.com
python scripts/deploy_frontend.py
```
Optional CDK context flags:
- `-c dry_run=false` to enable live cleanup (defaults to `true`)
- `-c enable_schedule=true` to enable the daily EventBridge rule (defaults to `false`)
- `-c model_id=<bedrock-model-id>` to override the Bedrock model

### 4. Seed & Teardown Demo Waste in AWS
> **Cost Warning:** `seed_waste.py` provisions real AWS resources (small gp3 volumes, Elastic IPs, snapshot, `t3.nano` EC2). Always run `teardown.py` when finished.

```bash
python scripts/seed_waste.py
# Run scan from the WasteLens dashboard or Step Functions console
python scripts/teardown.py
```

### Full Stack Teardown
```bash
python scripts/teardown.py
cdk destroy
```

## Estimated Running Cost (AWS)
When idle (on-demand DynamoDB, Lambda free tier, S3 + CloudFront free tier, schedule disabled by default): **< \$1/month** excluding any demo resources you intentionally seed.
