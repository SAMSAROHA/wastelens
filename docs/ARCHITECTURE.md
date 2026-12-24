# WasteLens Architecture & Design Decisions

This document explains the cloud architecture, security boundaries, data model, and engineering trade-offs behind WasteLens.

---

## 1. System Overview

WasteLens separates **read-only discovery** from **approval-gated remediation** across two independent execution paths:

1. **Scan Pipeline (Async, Step Functions):** Triggered daily by EventBridge or on-demand via `POST /scans/run`. Runs 6 stateless detector Lambdas in parallel, persists normalized findings and scan summaries to DynamoDB, enriches findings with Amazon Bedrock, and publishes a top-5 cost digest to SNS.
2. **Control Plane & Remediation (Sync, API Gateway + Cognito):** Serves the React SPA from private S3 via CloudFront OAC. Authenticated engineers inspect findings, preview dry-run actions, or approve remediations (`POST /findings/{id}/approve` or `POST /findings/bulk`), invoking an isolated `CleanupFn` Lambda.

---

## 2. IAM Least-Privilege & Defense-in-Depth

```mermaid
flowchart LR
    subgraph ReadOnly["ScannerRole (Read-Only)"]
        S1["ec2:Describe*<br/>cloudwatch:GetMetricStatistics<br/>elasticloadbalancing:Describe*<br/>rds:DescribeDBInstances"]
    end

    subgraph AIOnly["ExplainerRole (AI-Only)"]
        A1["bedrock:InvokeModel<br/>dynamodb:UpdateItem (Findings)"]
    end

    subgraph WriteGuard["CleanupRole (Approval-Gated)"]
        W1["ec2:CreateSnapshot / CreateTags"]
        W2["DeleteVolume / ReleaseAddress<br/>DeleteSnapshot / StopInstances<br/>DeleteLoadBalancer / StopDBInstance<br/>CONDITION: aws:ResourceTag/wastelens:ignore != true"]
    end

    ScanFn --> ReadOnly
    ExplainFn --> AIOnly
    CleanupFn --> WriteGuard
```

### Why Separate Roles?
- A bug or compromise in a detector cannot mutate or delete any AWS resource.
- Even if a protected production resource (`wastelens:ignore=true`) were somehow passed to `CleanupFn`, **IAM itself denies the destructive API call** via `StringNotEquals` on `aws:ResourceTag/wastelens:ignore`.
- `DRY_RUN=true` is enforced via Lambda environment variable in production—client requests cannot override it.

---

## 3. DynamoDB Data Model

WasteLens uses two on-demand (`PAY_PER_REQUEST`) DynamoDB tables:

### `Findings` Table
| Attribute | Key | Example | Purpose |
|---|---|---|---|
| `pk` | Partition Key | `123456789012#2026-12-21T05:00:00Z#a1b2c3d4` | Fetch all findings for a scan in one `Query` |
| `sk` | Sort Key | `vol-0a1b2c3d4e5f` | Unique resource identifier within the scan |
| `findingId` | GSI (`findingId-index`) | `2026-12-21T05:00:00Z_a1b2c3d4__vol-0a1b2c3d4e5f` | O(1) lookup for `POST /findings/{id}/approve` |
| `type` | Attribute | `ebs_unattached`, `rds_idle`, etc. | Detector category |
| `monthlyCost` | Attribute (`Decimal`) | `20.00` | Deterministic monthly USD estimate |
| `riskLevel` | Attribute | `low` / `medium` / `high` | Remediation risk classification |
| `status` | Attribute | `open` / `approved` / `cleaned` / `ignored` | Lifecycle state |

### `Scans` Table
| Attribute | Key | Example | Purpose |
|---|---|---|---|
| `accountId` | Partition Key | `123456789012` | Partition per AWS account |
| `scanId` | Sort Key | `2026-12-21T05:00:00Z#a1b2c3d4` | Chronological ordering (`ScanIndexForward=False` gets latest) |
| `totalMonthlySavings` | Attribute (`Decimal`) | `254.20` | Aggregate open monthly waste |
| `findingCount` | Attribute (`Number`) | `11` | Total findings in scan |

---

## 4. Two-Phase Pre-Flight, Quarantine & Restore

1. **Two-Phase Pre-Flight (`src/preflight.py`):** Pre-flight checks (IaC origin tags + AMI/Target Group/Security Group reverse dependencies + deterministic 0–99 confidence score) run at scan time for UI visibility **and re-run inside `CleanupFn` immediately before any live destructive API call**. Blocker dependencies and IaC-managed resources are refused by default to prevent outages and Terraform/CDK drift.
2. **Lifecycle Carry-Forward (`src/handlers/store_handler.py`):** Every new scan reads the prior scan's findings to preserve `ignored`, `quarantined` (with `quarantineUntil` / `snapshotId`), and restorable `cleaned` states across rescans.
3. **Quarantine Expiry Sweeper (`src/handlers/sweeper_handler.py`):** Daily EventBridge-triggered Lambda that checks `quarantineUntil <= now` and executes final cleanup honoring `DRY_RUN`.
4. **Per-Type Reversibility:** EBS volumes (recreated from safety snapshot with a new Volume ID) and EC2/RDS instances (restarted) support **1-Click Restore**; Elastic IPs, Snapshots, and Load Balancers are explicitly flagged as **Irreversible** in confirmation dialogs.

---

## 5. Key Engineering Trade-Offs

| Decision | Choice Made | Why |
|---|---|---|
| **Cost math** | Deterministic Python (`src/pricing.py`) | LLMs hallucinate pricing; deterministic code guarantees repeatable numbers while Bedrock focuses purely on human-readable guidance. |
| **Orchestration** | AWS Step Functions `Map` | Built-in retries, error catches, parallel fan-out across 6 detectors, and visual execution traces without managing queues. |
| **Frontend hosting** | S3 + CloudFront (OAC) | Cheaper, simpler, and demonstrates private S3 Origin Access Control + SPA `403`/`404 → /index.html` routing. |
| **Local development** | `moto` in-memory AWS mock (`scripts/local_server.py`) | Runs the exact same Python detectors, DynamoDB queries, and cleanup handlers offline with zero Docker or AWS account setup. |
