# WasteLens v2 Upgrade Plan (Revised): Safe, Reversible, IaC-Aware FinOps

Goal: move WasteLens beyond "list of idle resources" tools (Trusted Advisor, Compute Optimizer, Vantage) by making remediation **safe to approve, reversible where AWS allows it, and aware of Infrastructure-as-Code**. Everything must work offline in `moto` and online on AWS.

> Review notes: changes from the first draft are marked **[NEW]**, **[CHANGED]** or **[REMOVED]**.

---

## 1. Features

### A. Blast-Radius and IaC Drift Pre-Flight Check
- **IaC origin detection** from tags (`aws:cloudformation:stack-name`, `aws:cdk:path`, `ManagedBy=terraform`, `TerraformWorkspace`): ClickOps vs Terraform vs CDK vs CloudFormation.
- **Reverse dependency checks** (read-only):
  - Snapshot backing an AMI → **blocker**
  - ALB/NLB with attached Target Groups → warning
  - Elastic IP allowlisted (`<ip>/32`) in a Security Group → warning
- **IaC removal snippet** (Terraform / CDK commands) instead of console deletion for IaC-managed resources.
- **Owner and environment** extracted from `Owner`/`Team` and `Env`/`Environment` tags.
- **[CHANGED] Two-phase check.** Pre-flight runs at scan time (for display) **and again inside `CleanupFn` immediately before any destructive call**. If a blocker appears between scan and approval, cleanup is refused. This prevents acting on stale scan data.
- **[NEW] Hard guardrails in cleanup:**
  - Blocker dependency → live remediation refused (dry-run still allowed).
  - IaC-managed → live remediation refused by default; the UI shows the IaC snippet instead. Override only via explicit `force=true` from the API (not exposed in the demo UI).
  - `Env=prod` → requires typing the resource ID to confirm in the UI.

### B. Quarantine (7-day grace period) and Restore
**[CHANGED] Per-type behaviour, because not every action can be undone in AWS:**

| Type | Quarantine action | Still billed while quarantined? | Final cleanup | Restore |
|---|---|---|---|---|
| EBS volume | Safety snapshot + tag | Yes | Delete volume | **Recreate volume from safety snapshot** (new volume ID) |
| EC2 instance | Stop + tag | Compute no, EBS yes | Stays stopped | **Start instance** |
| RDS instance | Stop + tag (AWS auto-starts after 7 days) | Compute no | Stop / final snapshot | **Start instance** |
| Elastic IP | Tag only | Yes | Release | **Not reversible** (IP may be lost) |
| Snapshot | Tag only | Yes | Delete | **Not reversible** |
| Load balancer | Tag only | Yes | Delete | **Not reversible** |

- `POST /findings/{id}/quarantine` and `POST /findings/{id}/restore`.
- UI marks non-reversible actions with an **"Irreversible"** label in the confirm dialog.
- **[NEW] Quarantine expiry sweeper.** A small daily `SweeperFn` Lambda (EventBridge) finds resources with `wastelens:quarantined-until` in the past and runs final cleanup (respecting `DRY_RUN`). Without this, quarantine is only a tag. Offline demo gets a **"Fast-forward 7 days"** button to show expiry.
- **[NEW] RDS caveat** shown in UI: AWS automatically restarts stopped RDS after 7 days, so quarantine for RDS is capped at 7 days.

### C. Confidence Score (0–99) and Off-Hours Parking Simulator
- Deterministic score from: waste type, environment, IaC origin, dependencies; itemised signals shown in the drawer.
- Score bands: **High ≥ 75** (safe to remediate), **Medium 45–74** (review), **Low < 45** (quarantine or park instead).
- **Parking simulator** for EC2 and RDS: Business hours (73% saving), Extended workday (64%), Weekends only (36%), with monthly/annual savings and a copyable **EventBridge Scheduler** command.
- **[CHANGED]** Parking stays "generate command only" in v2. Actually creating schedules needs a Scheduler execution role and is listed under Future Work.

### D. **[NEW] Finding lifecycle that survives rescans (bug fix)**
Today every scan writes fresh findings with `status=open`, so **ignored and quarantined resources reappear as open after the next scan**. Fix in `store_handler`:
- Carry forward `ignored`, `quarantined` (with `quarantineUntil`, `snapshotId`) and `cleaned` (with `snapshotId`, for restore) from the previous scan.
- Defined lifecycle:

```mermaid
stateDiagram-v2
    [*] --> open
    open --> ignored
    open --> quarantined
    open --> cleaned
    quarantined --> cleaned: sweeper / manual
    quarantined --> open: restore
    cleaned --> restored: recreate EBS from snapshot
    ignored --> open: un-ignore
```

### E. **[NEW] Owner view (small)**
Owner is already extracted by pre-flight, so add an "Open waste by owner / environment" table on Analytics. Low effort, high value.

### **[REMOVED] from v2 scope**
- Carbon/GreenOps estimates, policy-as-code export, FinOps grade, multi-account Organizations. Kept for Future Work to avoid UI bloat.

---

## 2. Execution Steps

| Step | Work | Files | Done when |
|---|---|---|---|
| 1 | Pre-flight engine wired into 6 detectors and stored | `src/preflight.py`, `src/detectors/*`, `store_handler.py` | **Done (untested)** |
| 2 | Lifecycle carry-forward across scans | `store_handler.py` | Ignored/quarantined survive a rescan in tests |
| 3 | Quarantine, restore, pre-cleanup re-check, guardrails | `cleanup_handler.py`, `api_handler.py` | Unit tests for every row of the table above |
| 4 | Sweeper Lambda + CDK: IAM (`DescribeImages`, `DescribeSecurityGroups`, `DescribeTargetGroups`, `StartInstances`, `CreateVolume`, `DeleteTags`, `rds:StartDBInstance`), routes, daily rule | `src/handlers/sweeper_handler.py`, `infra/wastelens_stack.py` | `cdk synth` + CDK assertion test |
| 5 | Local demo: seed ClickOps dev, Terraform ALB with Target Group, CDK RDS, prod-tagged volume, AMI-backed snapshot; quarantine/restore/fast-forward endpoints | `scripts/local_server.py` | Every new state reachable from the UI |
| 6 | Tests | `tests/test_preflight.py`, `tests/test_lifecycle.py`, `tests/test_cleanup_and_api.py` | All tests pass (existing 24 + new) |
| 7 | UI: Confidence and Origin columns, Quarantined tab, Pre-flight card, IaC snippet, parking simulator, Quarantine/Restore buttons, irreversible warnings, prod typed-confirm, owner table | `frontend/src/...` | `tsc`, `eslint`, `vite build` clean |
| 8 | Docs: README feature section + lifecycle diagram, ARCHITECTURE update | `README.md`, `docs/ARCHITECTURE.md` | Diagrams render on GitHub |
| 9 | Full verification and start local demo | all | You review at `http://localhost:5173` |

---

## 3. Risks

| Risk | Mitigation |
|---|---|
| Pre-flight adds API calls per resource (e.g. `DescribeImages` per snapshot) | Batch where possible (one `DescribeImages` call per scan, map snapshot IDs locally) |
| `moto` may not support some filters (e.g. SG `ip-permission.cidr`) | Fall back to client-side filtering; checks wrapped so a failure never breaks a scan |
| Restored EBS gets a new volume ID | Show the new ID clearly and record it in the audit log |
| Existing detector tests assume old payload shape | Only additive `preflight` key; run full suite after each step |

## 4. Rules
- All scoring and pre-flight logic is deterministic Python; no AI in the offline demo.
- **No commit or push to GitHub without your explicit approval.**

## 5. Future Work
Apply parking schedules automatically, carbon estimates, policy-as-code export, FinOps health grade, AWS Organizations multi-account scanning.
