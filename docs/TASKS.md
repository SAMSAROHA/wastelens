# WasteLens: Execution Task List (for the implementing agent)

Project root: `C:\Users\somil\.gemini\antigravity\scratch\wastelens`
Read `docs/PLAN.md` first. Language: **Python 3.11+** (CDK in Python, Lambdas in Python). Do not touch anything outside this folder.

## Ground rules
- Do tasks in order. After each task: run its **Verify** step, then tick the box.
- Detectors are pure functions: take a boto3 client, return a list of finding dicts. Finding shape: `{type, resourceId, region, monthlyCost, details}`.
- Dollar amounts come from code, never from the LLM. Bedrock only writes explanations and risk ratings.
- Cleanup never runs without approval. Dry-run is the default. Resources tagged `wastelens:ignore=true` are always skipped.
- No hard-coded secrets, account IDs or regions (use env vars / CDK context).
- Keep IAM least-privilege: scanner role read-only, cleanup role separate.
- If a command can't run (no Python/Node/AWS creds), write the code anyway and note it in `README.md` under "Not yet verified".

## Phase 0: Environment
- [x] 0.1 Create `.venv`, `pip install -r requirements-dev.txt`. **Verify:** `pytest` passes the existing EBS test.
- [x] 0.2 Add `pyproject.toml` or `pytest.ini` (set `pythonpath = .`) and `ruff` config. **Verify:** `ruff check .` is clean.

## Phase 1: Detectors (`src/detectors/`)
Each gets a moto test in `tests/`.
- [x] 1.1 `eip.py`: unassociated Elastic IPs (~\$3.65/month each).
- [x] 1.2 `snapshots.py`: snapshots older than 90 days whose source volume no longer exists (price \$0.05/GB-month).
- [x] 1.3 `ec2_idle.py`: running instances with average CPU < 5% over 7 days (CloudWatch `GetMetricStatistics`); cost from a small instance-type price table.
- [x] 1.4 Update `ebs.py`: add `region` and `details`, and honor the shared finding shape.
- [x] 1.5 `src/detectors/__init__.py`: export `ALL_DETECTORS` list.
- [x] 1.6 `src/pricing.py`: one place for price lookups (static table first, Pricing API later as a stretch). **Verify:** `pytest` is green.

## Phase 2: Lambda handlers (`src/handlers/`)
- [x] 2.1 `scan_handler.py`: input `{detector}`; runs one detector, returns findings.
- [x] 2.2 `store_handler.py`: writes findings to DynamoDB (`Findings`) and a summary row to `Scans`.
- [x] 2.3 `explain_handler.py`: for each finding, calls Bedrock (model ID from env var `MODEL_ID`) with a strict JSON-output prompt, returning `{explanation, riskLevel}`. On any failure fall back to a templated explanation so the scan never fails. Put prompts in `src/prompts.py`.
- [x] 2.4 `digest_handler.py`: builds a summary (count, total monthly savings, top 5) and publishes to SNS.
- [x] 2.5 `api_handler.py`: routes `GET /findings`, `GET /scans/latest`, `POST /findings/{id}/approve`, `POST /findings/{id}/ignore`.
- [x] 2.6 `cleanup_handler.py`: for an approved finding, take a safety snapshot (EBS) or tag, then delete/release/stop. Honors `DRY_RUN` env var (default `true`) and the ignore tag. **Verify:** moto tests for the API handler and cleanup (dry-run and real).

## Phase 3: Infrastructure (`infra/`, CDK Python)
- [x] 3.1 `app.py` and `cdk.json`; stack `WasteLensStack` in `infra/wastelens_stack.py`.
- [x] 3.2 DynamoDB tables `Findings` and `Scans` (on-demand billing, RemovalPolicy.DESTROY for easy teardown).
- [x] 3.3 Lambdas (Python 3.12, small memory, 30–60s timeout) with separate roles: scanner (read-only EC2/CloudWatch/ELB/Pricing, DynamoDB write), explainer (`bedrock:InvokeModel` only), cleanup (narrow EC2 write actions, `CreateSnapshot`, `DeleteVolume`, `ReleaseAddress`, `DeleteSnapshot`, `StopInstances`).
- [x] 3.4 Step Functions state machine: parallel Map over detectors → store → explain → digest. Add retries and a catch.
- [x] 3.5 EventBridge Scheduler: daily trigger (disabled by default, with a context flag to enable).
- [x] 3.6 SNS topic with an email subscription from CDK context `alert_email`.
- [x] 3.7 API Gateway (REST or HTTP) + Cognito user pool authorizer.
- [x] 3.8 S3 bucket + CloudFront for the frontend (Origin Access Control, auto-delete objects on destroy).
- [x] 3.9 Outputs: API URL, user pool ID/client ID, CloudFront URL. **Verify:** `cdk synth` succeeds with no errors; add a simple CDK assertions test.

## Phase 4: Demo data and scripts (`scripts/`)
- [x] 4.1 `seed_waste.py`: creates ~10 tiny wasteful resources (a few unattached 1–8 GB volumes, 2 unassociated EIPs, an old snapshot, one `t3.nano` idle instance), all tagged `wastelens:demo=true`.
- [x] 4.2 `teardown.py`: deletes everything tagged `wastelens:demo=true`.
- [x] 4.3 `README` section on running both, with a cost warning.

## Phase 5: Frontend (`frontend/`, React + Vite)
- [x] 5.1 Scaffold Vite React app. Config from `config.json` generated from CDK outputs.
- [x] 5.2 Cognito login (Amplify JS auth library only, or `amazon-cognito-identity-js`).
- [x] 5.3 Dashboard: total monthly savings card, findings table (type, resource, cost, risk, explanation, status), filter by type.
- [x] 5.4 Buttons: Approve cleanup, Ignore. Show a confirm dialog and a dry-run badge.
- [x] 5.5 `scripts/deploy_frontend.py` or a doc'd command: build, sync to S3, invalidate CloudFront.

## Phase 6: Quality and docs
- [x] 6.1 GitHub Actions `.github/workflows/ci.yml`: ruff, pytest, `cdk synth`.
- [x] 6.2 Architecture diagram (Mermaid in README, plus an exported PNG if possible).
- [x] 6.3 README: problem, architecture, design decisions (why Step Functions, why deterministic cost math, why read-only scanner), security model, deploy steps, estimated running cost, teardown steps.
- [x] 6.4 `docs/RESUME.md`: resume bullets with placeholders for real numbers, plus a 60-second demo script.

## Stretch (only if everything above is done)
Idle load balancers, idle RDS, Pricing API integration, savings trend chart, Bedrock Guardrails.

## Definition of done
`pytest` green, `ruff` clean, `cdk synth` OK, `seed_waste.py` → scan → dashboard → approve → resource gone works in a real account, README complete, teardown script tested.
