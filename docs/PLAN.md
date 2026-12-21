# WasteLens: 5-Day Resume Project Plan

**Tagline:** See the small leaks in your AWS bill, and plug them.

**Goal:** A deployed, documented, cost-safe AWS project that shows cloud, serverless, IaC, security and applied-AI skills to recruiters.

## 1. What it does
Scans an AWS account on a schedule, finds idle or forgotten resources, estimates monthly savings, explains each finding in plain English using Bedrock, and lets you approve a safe cleanup from a dashboard.

## 2. Scope (solo, 5 days)
**Detectors (4 core):** unattached EBS volumes, unassociated Elastic IPs, old snapshots, idle EC2 (CPU < 5% for 7 days).
**Stretch:** idle load balancers, idle RDS.
**Cut:** multi-account support, Slack, auto-delete without approval.

## 3. Architecture
```mermaid
flowchart LR
  EB[EventBridge Scheduler] --> SF[Step Functions]
  SF --> D[Detector Lambdas]
  D -->|read-only role| AWS[(AWS account)]
  D --> F[Findings Lambda]
  F --> BR[Bedrock: explain + risk]
  F --> DDB[(DynamoDB)]
  UI[S3 + CloudFront React app + Cognito] --> API[API Gateway + Lambda]
  API --> DDB
  API --> CL[Cleanup Lambda: snapshot, then delete]
  F --> SNS[SNS email digest]
```
- Hosting on S3 + CloudFront is cheaper and simpler than Amplify.
- Scanner role is read-only. Cleanup is a separate role, used only after approval.
- Savings math comes from the Pricing API. The LLM only explains and rates risk.
- Everything is defined in CDK (Python or TypeScript).

## 4. Day-by-day
| Day | Work | Done when |
|-----|------|-----------|
| 1 | Repo, CDK skeleton, DynamoDB, IAM roles, seed script for wasteful demo resources, Budget alert, Bedrock access | `cdk deploy` works and demo waste exists |
| 2 | 4 detectors, pricing estimates, Step Functions workflow, unit tests with moto | A scan writes findings to DynamoDB |
| 3 | Bedrock explanations and risk rating, SNS digest, API Gateway + Cognito | API returns findings, email digest arrives |
| 4 | React dashboard (findings table, total savings, approve button), cleanup Lambda with dry-run and safety snapshot | End-to-end approve → resource gone |
| 5 | CI (GitHub Actions: lint, test, `cdk synth`), architecture diagram, README, demo video/GIF, teardown script, resume bullets | Public repo is polished |

## 5. What makes it resume-worthy
- **Real, measurable outcome:** "found \$X/month of waste in a test account".
- **Security:** least-privilege IAM, separate read and write roles, human approval, Bedrock Guardrails, no secrets in the repo.
- **Engineering quality:** IaC, tests, CI, a teardown script, cost controls.
- **Architecture decisions** written in the README: why Step Functions, why deterministic cost math, why S3+CloudFront.

## 6. Portfolio deliverables
1. Public GitHub repo with a clear README (problem, architecture diagram, screenshots, deploy steps, cost of running it).
2. 60–90 second demo video or GIF.
3. Short write-up (blog or LinkedIn post) with the results.
4. A "Design decisions and trade-offs" section.

## 7. Resume bullets (fill in the numbers)
- Built **WasteLens**, a serverless AWS cost-optimization tool that scans for idle resources (EBS, EC2, EIPs, snapshots) and identified **\$X/month** of waste in a test environment.
- Orchestrated detection with **Step Functions, Lambda and EventBridge**, storing findings in **DynamoDB**, with the whole stack as code in **AWS CDK**.
- Used **Amazon Bedrock** to generate plain-English remediation guidance and risk ratings, keeping cost calculations deterministic through the AWS Pricing API.
- Secured it with **least-privilege IAM, Cognito auth, approval-gated cleanup and safety snapshots**, and added CI with **GitHub Actions** and **moto** tests.

## 8. Risks
| Risk | Mitigation |
|------|-----------|
| Surprise AWS bill | Budget alert, tiny resources, teardown script |
| Deleting something important | Approval gate, safety snapshot, `wastelens:ignore` tag |
| Scope creep | Stick to 4 detectors, and cut the UI before the backend |
| Bedrock access delay | Request access on day 1 |

## 9. Start now
1. Set an AWS Budget alert (\$5) and request Bedrock model access.
2. `cdk init` the project.
3. Write the seed script and build the EBS detector end to end first.
