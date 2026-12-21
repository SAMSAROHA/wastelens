# WasteLens: Resume Bullets & 60-Second Demo Script

## Resume Bullets (fill in your measured numbers after running a live scan)
- Built **WasteLens**, a serverless AWS cost-optimization platform that detects idle cloud resources (unattached EBS volumes, unassociated Elastic IPs, orphaned snapshots, and low-CPU EC2 instances) and surfaced **\$[X]/month** in simulated waste.
- Orchestrated parallel detection, persistence, AI enrichment, and email digests using **AWS Step Functions, Lambda (Python 3.12), EventBridge, DynamoDB, and SNS**, defined end-to-end as IaC with **AWS CDK**.
- Integrated **Amazon Bedrock** to generate plain-English remediation guidance and risk ratings while keeping all cost math deterministic in Python, with automatic fallback if the model is unavailable.
- Secured cleanup operations with **least-privilege IAM** (separate read-only scanner and narrow cleanup roles), **Cognito JWT** API authorization, **dry-run defaults**, and automated **EBS safety snapshots**.
- Added automated quality gates with **pytest (`moto`)**, **ruff**, **CDK assertions**, and **GitHub Actions CI**.

## 60-Second Demo Script
1. **0:00–0:10 (Problem):** "Companies waste 10–30% of their AWS bill on forgotten resources—unattached EBS volumes, idle Elastic IPs, old snapshots. Each leak is too small for anyone to own."
2. **0:10–0:25 (Scan):** Show the seeded account, trigger the **Step Functions** state machine, and show the 4 detector Lambdas running in parallel, storing findings in **DynamoDB**, and enriching them via **Bedrock**.
3. **0:25–0:45 (Dashboard):** Open the **CloudFront + React** dashboard (signed in with **Cognito**). Point out the open monthly savings card, deterministic cost estimates, and Bedrock's plain-English explanations + risk badges.
4. **0:45–0:60 (Safe Cleanup):** Point out the **DRY-RUN** / safety-snapshot model, click **Approve Cleanup** on an unattached volume, and show it snapshot + delete cleanly. Mention `scripts/teardown.py` and `cdk destroy`.
