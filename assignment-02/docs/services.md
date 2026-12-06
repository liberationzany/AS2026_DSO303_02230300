# Services

Every service in the design: its role, why it was chosen over the obvious alternative, how it is configured
(values from `infra/exam-platform.yaml` and `infra/edge.yaml`), and what it connects to.

## Edge and frontend

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **Route 53** | DNS for `exams.example.edu` | Alias A/AAAA records to CloudFront are free and follow its IPs. An external DNS host would need a CNAME and cannot alias the zone apex. | Hosted zone for `DomainName` with alias A + AAAA records | CloudFront |
| **AWS WAF** | Filters HTTP attacks and brute-force login attempts at the edge | Runs on CloudFront before traffic reaches the Region; Shield Advanced costs $3,000/month and is unnecessary at this scale | `CLOUDFRONT` scope. Managed rule groups CommonRuleSet (body-size rule excluded because a batch of long answers can exceed 8 KB) and KnownBadInputs. Rate rule: 1,000 requests per IP per 5 min on `/api/auth/login` only, so a campus NAT shared by many students is not blocked during the exam | CloudFront |
| **CloudFront** | One HTTPS origin for the SPA and the API; caches static files close to Bhutan | Serving the SPA from S3 website hosting would need a public bucket and has no TLS on a custom domain. An ALB would add a fixed ~$20/month and no caching. | PriceClass_200 (includes India and Asia edges), HTTP/2 and HTTP/3, TLS 1.2+. Default behaviour → S3 via OAC (CachingOptimized). `/api/*` → API Gateway (CachingDisabled, AllViewerExceptHostHeader). | WAF, S3 frontend, API Gateway, ACM |
| **ACM** | TLS certificate for the custom domain | Free, auto-renewing; must live in us-east-1 for CloudFront | DNS-validated (optional parameter `CertificateArn`) | CloudFront |
| **S3 frontend bucket** | Hosts the static SPA (`index.html`, `app.js`, `styles.css`, `config.js`) | Cheaper and simpler than containers for static files; no servers to patch | Block Public Access on, SSE-S3, bucket policy allows only `cloudfront.amazonaws.com` with `AWS:SourceArn` = the distribution | CloudFront (OAC) |

## Identity

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **Cognito user pool** | Sign-in and roles for students, tutors and admins | Managed MFA, password policy and JWTs, and no user table to secure. A self-built JWT service would be a security liability. | Admin-created users only (no self sign-up), optional TOTP MFA, password minimum 10. Groups `Students`, `Tutors`, `Admins`. App client with `USER_PASSWORD_AUTH`, 4-hour access/ID tokens and 1-day refresh. | API Gateway (JWT authorizer), API Lambda (`AdminCreateUser`, `AdminAddUserToGroup`), notifier (`AdminGetUser` for emails) |

## API and compute

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **API Gateway HTTP API** | Public REST entry point behind CloudFront | About 70 % cheaper than a REST API and has a built-in JWT authorizer. Usage plans and request validation are not needed. | Routes `GET /health`, `POST /auth/login` (no auth) and `ANY /{proxy+}` (JWT, Cognito issuer/audience). Stage throttling 1,000 rps, 2,000 burst. CORS for the frontend origin. | CloudFront, Cognito, API Lambda |
| **Lambda `exam-api`** | All synchronous business logic (exams, attempts, autosave, uploads, results, admin) | Pay per request. It scales from 0 to the exam peak in seconds, with no idle cost in the 10 quiet months. ECS Fargate would need at least 2 tasks always on and slower scale-out. | Python 3.12, arm64 (about 20 % cheaper than x86), 512 MB, 15 s timeout. VPC: app subnets in both AZs, `exam-lambda-sg` (egress only). Alias `live` with optional provisioned concurrency (`ProvisionedConcurrency` parameter, 50 in exam windows). Active X-Ray tracing. | API Gateway, DynamoDB, Aurora, S3, SQS marking/notify, Secrets Manager, Cognito, CloudWatch |
| **Lambda `exam-marker`** | Marks a submitted attempt | Decouples marking from the submit click | 256 MB, 60 s, reserved concurrency **20** (caps Aurora connections), SQS batch 10 with partial batch responses | SQS marking, DynamoDB, Aurora |
| **Lambda `exam-submission-processor`** | Validates and records an upload, emails the tutor | Event-driven; no polling | 256 MB, 60 s, SQS batch 5 | SQS submission-events, S3, Aurora, SES |
| **Lambda `exam-notifier`** | Sends results emails after release | Isolates SES rate limits from the API | 256 MB, 60 s, reserved concurrency **5** (SES sending rate) | SQS notify, Cognito, SES |
| **Lambda `exam-db-migrate`** | Idempotent schema migration and course seed, run by the pipeline | Keeps schema in code with no bastion host | 256 MB, 120 s, invoked by `deploy.sh` | Aurora |

## Data

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **DynamoDB `exam-answers`** | Autosaved answers: about 100 writes/s at peak | Single-digit-ms writes at any scale, no connections to pool, pay per write. Doing this in Aurora would add about 100 tx/s and connection pressure during the most critical 2 hours. | On-demand capacity. PK `attempt_id`, SK `item` (`META` or `Q#001`…). Point-in-time recovery (35 days). SSE with the CMK. | API Lambda, marker (through the gateway endpoint) |
| **Aurora PostgreSQL** | Relational data: courses, exams, questions, attempts, results, submissions | Results and reports need joins and transactions. Aurora fails over faster (usually under 30 s) than RDS Multi-AZ (60–120 s), and its storage is 6-way replicated across 3 AZs. | Engine aurora-postgresql. Writer `exam-aurora-a` in AZ-a and reader `exam-aurora-b` in AZ-b, both promotion tier 0. `db.r6g.large` (parameter). Storage encrypted with the CMK. Backup retention 35 days (PITR). `ManageMasterUserPassword` (Secrets Manager). Deletion policy Snapshot. Data subnets only; SG `exam-db-sg` allows 5432 from `exam-lambda-sg` only. | API Lambda, workers, Secrets Manager, KMS, AWS Backup |
| **S3 `exam-uploads`** | Assignment files, kept 5 years | Unlimited, 11 nines durability, presigned uploads. EFS costs about 10× per GB and cannot be reached by browsers directly. | Block Public Access. SSE-KMS with bucket key (cuts KMS requests about 99 %). Versioning. TLS-only policy. CORS `PUT` from the site. Lifecycle Standard → Standard-IA 30 d → Glacier IR 180 d → Deep Archive 365 d → expire 1,830 d; noncurrent versions expire after 30 d. Event notification `s3:ObjectCreated:*` on prefix `submissions/` → SQS. Deletion policy Retain. | Browser (presigned PUT), API Lambda, submission Lambda, SQS |
| **S3 `exam-logs`** | CloudTrail log archive | Cheap and immutable-friendly | SSE-S3, TLS-only, CloudTrail bucket policy, expire after 400 days | CloudTrail |

## Messaging and email

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **SQS** (`submission-events`, `marking`, `notify`) | Buffers async work so spikes never hit Aurora or SES directly | Simpler and cheaper than EventBridge Pipes or Step Functions for a single consumer each; built-in retry with a DLQ | Standard queues, SSE-KMS, visibility timeout 180 s / 180 s / 120 s (at least 2× the 60 s consumer timeout, so a slow batch is not redelivered mid-run), redrive to a DLQ after 5 receives | S3, API Lambda, worker Lambdas |
| **SQS DLQs** (×3) | Hold poison messages for inspection | Failures stay visible instead of disappearing | 14-day retention; alarm when depth > 0 | CloudWatch alarms |
| **SES** | Tutor "new submission" and student "results released" emails | Pennies per thousand emails. SNS email cannot be templated per recipient. | Verified sender identity `noreply@exams.example.edu`; the IAM policy allows `ses:SendEmail` only from that address | Submission Lambda, notifier |
| **SNS `exam-ops-alarms`** | Pages the on-call team when an alarm fires | Native alarm target | Email subscription `OpsEmail` | CloudWatch alarms |

## Network

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **VPC** | Private network for Lambda ENIs and Aurora | Aurora must be in a VPC; keeping Lambda inside lets the DB stay non-public | `10.20.0.0/16`. Per AZ: public `/24` (NAT), private app `/24` (Lambda), private data `/24` (Aurora, no internet route). | Everything below |
| **Internet gateway** | Internet access for the public subnets | Required for NAT | One per VPC | NAT gateways |
| **NAT gateway** (×2) | Outbound internet for Lambdas (SES, Cognito, Secrets Manager endpoints) | One per AZ, so losing an AZ does not cut the other AZ's egress. A single NAT would be a SPOF; NAT instances need patching. | Elastic IP each, per-AZ route tables | App subnets, internet gateway |
| **Gateway endpoints** (S3, DynamoDB) | Private, free routes to S3 and DynamoDB | Keeps the busiest traffic (autosave, uploads checks) off the NAT and avoids its $0.059/GB charge | Attached to both app route tables | Lambdas, S3, DynamoDB |
| **Security groups** | `exam-lambda-sg` (egress only), `exam-db-sg` (5432 from the Lambda SG) | SG references instead of CIDRs survive IP changes | Least privilege | Lambdas, Aurora |

## Security, operations and delivery

| Service | Role | Why over an alternative | Configuration | Connects to |
|---|---|---|---|---|
| **Secrets Manager** | Aurora master credentials | RDS-managed secret rotates itself, and the password never appears in templates or environment variables. SSM Parameter Store has no native RDS rotation. | `ManageMasterUserPassword: true`. Lambdas look the secret up with `rds:DescribeDBClusters` and cache it per container. | Aurora, Lambdas |
| **KMS CMK** `alias/exam-data` | Encrypts DynamoDB, uploads, SQS, Aurora storage and the secret | Customer-managed key: key policy, CloudTrail audit and yearly rotation, versus the AWS-owned default key | Rotation on | All data services |
| **IAM** | `exam-lambda-role` least privilege | Per-resource ARNs, not `*` | DynamoDB on one table; S3 on the uploads bucket; SQS on three queues; `secretsmanager:GetSecretValue` on the RDS secret; KMS Decrypt/GenerateDataKey on the CMK; `ses:SendEmail` conditioned on the from-address; `cloudwatch:PutMetricData` conditioned on namespace `ExamPlatform` | Lambdas |
| **CloudWatch** | Logs, metrics, alarms, dashboards | Native; no agent | Log groups with 30-day retention (bounded cost). Custom `ExamPlatform/ApiLatency` metric per route. 8 alarms: API errors, API throttles, API p95 latency, 3 DLQs not empty, Aurora writer CPU, DynamoDB throttles. All alarms → SNS. | Lambdas, SQS, Aurora, DynamoDB, SNS |
| **X-Ray** | Request traces across API Gateway → Lambda → DynamoDB/Aurora | Finds the slow hop at peak | Active tracing on all functions | Lambdas |
| **CloudTrail** | Audit trail of API calls (who changed what) | Required for incident review | Multi-region trail, log file validation, to `exam-logs` | S3 logs |
| **AWS Backup** | Policy-based backups kept 5 years | One plan covers Aurora and DynamoDB with separate retention | Vault encrypted with the CMK. Daily rule (19:00 UTC) kept 35 days; monthly rule (1st of month) moved to cold storage after 90 days and kept 1,830 days. Selection lists the Aurora cluster and the answers table explicitly. | Aurora, DynamoDB |
| **CloudFormation** | All infrastructure as code (two stacks: regional, edge) | Native, no state file to host; drift detection | `exam-platform` (ap-southeast-1) and `exam-edge` (us-east-1), deployed by `scripts/deploy.sh` | All resources |
| **GitHub Actions** | CI/CD: a push to `main` redeploys | Already where the code lives; free minutes | `.github/workflows/assignment-02.yml`: deploys to Floci and runs both walkthroughs as smoke tests. An optional `aws` job uses OIDC to assume a deploy role (no long-lived keys). | CloudFormation, IAM OIDC |
</content>
</invoke>
