# Assignment 2: Architecture design and deployment

**Online exam and assignment platform** for about 8,000 students and 400 staff. Students sit timed exams whose
answers autosave every 30 seconds and upload assignments of up to 50 MB. Tutors are emailed about new
submissions and release marks. The design survives the loss of one Availability Zone and absorbs
3,000 students starting an exam within 5 minutes.

The system is serverless at the compute layer (API Gateway + Lambda). Autosave goes to DynamoDB,
relational data to Aurora PostgreSQL across two AZs, and files to KMS-encrypted S3 with a 5-year
lifecycle. Marking, upload processing and email run asynchronously through SQS. CloudFront, WAF and
Route 53 form the edge, and Cognito handles sign-in. The entire stack is CloudFormation, deployed by one
script and by GitHub Actions on every push to `main`.

| Deliverable | Where |
|---|---|
| Architecture diagram, layers, peak and AZ-loss explanation (≤300 words) | [`architecture/README.md`](architecture/README.md) |
| Two walkthroughs + AZ failure results | [`architecture/walkthroughs.md`](architecture/walkthroughs.md) |
| Services table (role, why, configuration, connections) | [`docs/services.md`](docs/services.md) |
| Cloud Architecture Lab design, simulations, failure test, scorecard | [`evidence/cloud-architecture-lab/`](evidence/cloud-architecture-lab/) and [`architecture/cloud-lab/`](architecture/cloud-lab/) |
| Deployment proof (both walkthroughs and the AZ failure run against the deployed stack) | [`evidence/aws-deployment/`](evidence/aws-deployment/) |
| Infrastructure as code | [`infra/`](infra/) |
| Application code (API, workers, SPA) | [`app/`](app/) |
| CI/CD | [`../.github/workflows/assignment-02.yml`](../.github/workflows/assignment-02.yml) |

## Repository layout

```
assignment-02/
├── app/
│   ├── backend/          api.py (HTTP API), workers.py (marker, submission, notifier, migrate), common.py
│   └── frontend/         index.html, app.js, styles.css (single-page app, no build step)
├── infra/
│   ├── exam-platform.yaml  regional stack, ap-southeast-1 (VPC, Lambda, API, data, queues, alarms, backup)
│   ├── edge.yaml           global stack, us-east-1 (WAF, CloudFront, OAC, Route 53, ACM)
│   └── github-oidc.yaml    one-time CI/CD bootstrap (OIDC deploy role, no stored keys)
├── scripts/
│   ├── deploy.sh         build → upload → both stacks → migrate → seed → publish frontend (idempotent)
│   ├── teardown.sh       delete both stacks (PURGE_DATA=yes also removes retained data)
│   ├── seed.sh           demo users (admin1, tutor1, student01–30) and a demo exam
│   └── simulate.sh       walkthrough1 | walkthrough2 | az-failure, transcript saved to evidence/
├── architecture/  docs/  evidence/
```

## Deploy

Prerequisites: Bash (Git Bash on Windows), Python 3.12, AWS CLI v2, and Docker for Floci.

### Local (Floci, used for the evidence)

```bash
./aws-floci-course/scripts/setup/floci-up.sh          # from the repo root; starts the emulator on :4566
cd assignment-02
./scripts/deploy.sh                                   # TARGET=floci is the default
./scripts/simulate.sh walkthrough1                    # exam start, autosave, crash recovery, submit, marking, email
./scripts/simulate.sh walkthrough2                    # 40 MB presigned upload, S3 → SQS → Lambda → Aurora + SES
./scripts/simulate.sh az-failure                      # Aurora failover + Lambda pinned to one AZ under load
```

`deploy.sh` prints the API URL and the frontend URL. Demo passwords are generated into `.local/` (git-ignored).
Running `deploy.sh` again changes nothing ("No changes to deploy").

### Real AWS

```bash
TARGET=aws ./scripts/deploy.sh                        # credentials from the environment / SSO profile
```

Edge parameters in `infra/edge.yaml`: `DomainName` (the stack creates its hosted zone and alias records) and an optional `CertificateArn` (ACM, us-east-1) for HTTPS on the custom domain.
On AWS the SES identity must be verified and the account moved out of the SES sandbox before mail
reaches unverified recipients.

### CI/CD

A push to `main` that touches `assignment-02/` runs `.github/workflows/assignment-02.yml`:

1. **floci** job: starts Floci inside the runner, runs `deploy.sh` twice (the second run proves idempotency),
   then runs both walkthroughs as smoke tests and uploads the transcripts as a build artifact.
2. **aws** job (enabled by setting the repository variable `AWS_DEPLOY_ROLE_ARN`): assumes the role from
   `infra/github-oidc.yaml` through GitHub OIDC, with no stored keys, behind a `production` environment
   that can require a reviewer. It then runs `TARGET=aws ./scripts/deploy.sh` and a health check.

One-time bootstrap for the AWS job:

```bash
aws cloudformation deploy --stack-name exam-github-oidc --template-file infra/github-oidc.yaml \
  --capabilities CAPABILITY_NAMED_IAM --parameter-overrides GitHubRepo=<owner>/<repo>
```

## Tear down

```bash
./scripts/teardown.sh                    # deletes exam-edge and exam-platform; keeps uploads bucket + final DB snapshot
PURGE_DATA=yes ./scripts/teardown.sh     # also deletes the retained uploads bucket, artifacts bucket and snapshots
```

The uploads bucket has `DeletionPolicy: Retain` and Aurora has `Snapshot`, so a normal teardown never
destroys student work.

## Floci and AWS differences

The same templates and scripts deploy to both targets. Where Floci behaves differently, `deploy.sh`
switches on `TARGET=floci`:

| Area | On AWS | On Floci | Why |
|---|---|---|---|
| DB credentials | `ManageMasterUserPassword` (RDS-managed secret, rotated) | `DbMasterPassword` parameter, stored in a template-managed secret | Floci ignores the managed-password flag, and its DB proxy does not accept a rotated password |
| Aurora reader AZ | `AvailabilityZone` on the instance | `deploy.sh` re-creates `exam-aurora-b` in AZ-b through the RDS API | Floci's CloudFormation ignores the instance AZ |
| Backup retention | 35 days from the template | Re-applied through the RDS API | Floci's CloudFormation drops the property |
| API authorizer | Cognito JWT authorizer on API Gateway | Lambda validates the token with Cognito `GetUser` (`UseJwtAuthorizer=false`) | Floci's tokens are not verifiable by a JWT authorizer |
| CloudFront | Serves SPA and `/api/*` | Created (control plane only). The SPA is served from S3 at `localhost:4566` and calls the API URL directly. | Floci has no CloudFront data plane |
| DB host and S3 URLs | Cluster endpoint; S3 virtual-host URLs | `DbHostOverride=floci`, `PublicS3Endpoint=http://localhost:4566` | Lambda containers reach the DB through the `floci` host; the browser reaches S3 on localhost |
| Instance class | `db.serverless` (Aurora Serverless v2, 0.5–16 ACU; changed in Assignment 3, was `db.r6g.large`) | `db.t4g.medium` | Local resource use |
| Custom metrics | Embedded Metric Format log lines (`MetricsMode=emf`), no API calls | `PutMetricData` (`MetricsMode=api`) | Floci builds no metrics from EMF lines (checked: 0 metrics from a test line) |
| X-Ray sampling | `AWS::XRay::SamplingRule` in the template (1 % + 1/s) | Same rule created through the X-Ray API by `deploy.sh` | Floci's CloudFormation skips the resource type |
| Lambda concurrency | Account limit (1,000) | Runtime API port pool, raised from 10 to 50 containers in `aws-floci-course/docker-compose.yml` | At 10, 19 concurrent students produced 500s. This is the bottleneck used in Assignment 3. |

## Cloud Architecture Lab

The design was built in the Cloud Architecture Lab (https://main.d35uam9e2t7o65.amplifyapp.com/#lab) by importing
[`architecture/cloud-lab/exam-platform.lab.json`](architecture/cloud-lab/exam-platform.lab.json) through *Export → Upload JSON*.
The file is generated from code (`python architecture/cloud-lab/build_lab_json.py`, add `upload` for the
walkthrough 2 variant), so the diagram and the stack stay in step.

| Image | What it shows |
|---|---|
| `01-design-canvas.png` | Full design: Region, VPC, 2 AZs × 3 subnet tiers, security groups, 40 services |
| `02-walkthrough1-autosave-simulation.png` | `PUT /api/attempts/{id}/answers`: Route 53 → WAF → CloudFront → API Gateway → Lambda → DynamoDB (IAM allowed) → SQS → HTTP 202 |
| `03-walkthrough2-upload-simulation.png` | Presigned PUT → S3 → SQS → event source mapping → workers in both AZs → HTTP 202 |
| `04-az-a-outage-autosave-still-200.png` | AZ-A outage injected: the request is served by Lambda in AZ-B, Aurora fails over, HTTP 200 |
| `05-az-a-outage-failure-lab-impact.png` | Impact: 4 resources failed, 8 dependents survived, 0 cascades |
| `06-analyze-scorecard.png` | Scorecard: Resilient. Availability 100, Resilience 95, Fault tolerance 100, Scalability 100, Security 85 |

## Demo video (to record)

Suggested 5-minute run, using commands from this README:

1. `deploy.sh` output, then the CloudFormation stacks and resources in the console or CLI (`aws cloudformation list-stack-resources`).
2. Frontend: sign in as `student01`, open the exam, answer, wait for "Saved", reload the tab and show the answers restored, then submit.
3. Sign in as `tutor1`: release results; the student sees the mark.
4. Upload a 40 MB PDF as a student. Show the object (`aws s3api head-object`: KMS, version ID), the tutor email (`curl localhost:4566/_aws/ses`) and the submissions table.
5. `simulate.sh az-failure`: watch the failover line and the 100 % success after it.
6. Push a small change to `main` and show the Actions run redeploying.
