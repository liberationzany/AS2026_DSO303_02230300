# Revised architecture (Assignment 3)

This is the Assignment 2 platform ([`../../assignment-02/architecture/`](../../assignment-02/architecture/README.md)) after
the cost, load and failure work in this assignment. The deployable source is still
[`assignment-02/infra/exam-platform.yaml`](../../assignment-02/infra/exam-platform.yaml). The changes below are in that
template and its code (commit `c2db84e`), so there is one stack, not a second copy.

Region **ap-southeast-1**, two AZs, budget **$1,000 a month** averaged over the year, **RPO 5 min**, **RTO 1 h**.

## Diagram: single points of failure marked

Legend: green = changed in Assignment 3 · amber `SPOF-n` = a single point of failure that is *accepted*
(see the table) · items without a marker have no single point of failure inside the Region.

```mermaid
flowchart LR
  classDef changed fill:#d8f3dc,stroke:#2d6a4f,color:#081c15
  classDef spof fill:#ffe8cc,stroke:#e8590c,color:#3d1d00

  S[Students 8,000<br/>3,000 per sitting] & T[Tutors / admins] --> R53[Route 53] --> WAF[WAF] --> CF[CloudFront<br/>India edges]
  CF -- "/*" --> FE[(S3 frontend)]
  CF -- "/api/*" --> APIGW[API Gateway HTTP API]
  COG["Cognito user pool<br/>SPOF-3 (one pool)"]:::spof -. tokens .- APIGW

  subgraph REGION["ap-southeast-1   SPOF-1: the Region"]
    subgraph VPC["VPC 10.20.0.0/16"]
      subgraph AZA["AZ a"]
        NATA[NAT-a]
        LA["API + worker Lambda ENIs"]
        AUA[("Aurora Serverless v2<br/>writer 0.5-16 ACU")]:::changed
      end
      subgraph AZB["AZ b"]
        NATB[NAT-b]
        LB["API + worker Lambda ENIs"]
        AUB[("Aurora Serverless v2<br/>reader = failover target, tier 0")]:::changed
      end
      GWE[S3 + DynamoDB gateway endpoints]
    end
    PC["Provisioned concurrency<br/>20 envs, exam windows only"]:::changed
    DDB[("DynamoDB answers<br/>on-demand, PITR enforced")]:::changed
    UP[("S3 uploads<br/>versioned, KMS, 5-y lifecycle")]
    Q[SQS submission / marking / notify<br/>+ DLQs, alarmed]
    W[Worker Lambdas<br/>marker reserved conc. 20]
    KMS["KMS CMK<br/>SPOF-2 (one key)"]:::spof
    OBS["CloudWatch: EMF metrics (no PutMetricData)<br/>8 alarms, X-Ray 1 % sampling"]:::changed
    BK[AWS Backup vault<br/>daily 35 d, monthly 5 y]
    SES[SES]
  end

  APIGW --> PC --> LA & LB
  LA & LB --> AUA
  AUA <-. "failover 6.3 s (F1)" .-> AUB
  LA & LB --> GWE --> DDB & UP
  S -- presigned PUT --> UP --> Q --> W --> AUA
  W -- NAT in own AZ --> SES
  KMS -. encrypts .- DDB & UP & AUA & Q
  BK -. copies .- DDB & AUA
  LA & LB & W -. logs + EMF .-> OBS
  GH["GitHub Actions to CloudFormation<br/>SPOF-4 (one pipeline, one function per role)"]:::spof -. deploys .-> REGION
```

## Single points of failure

| # | Component | Status | Why, and the decision |
|---|---|---|---|
| — | Aurora writer | **Removed** (Assignment 2) and **measured** | The reader in AZ-b is promotion tier 0. F1 failed the writer over in **6.3 s** with 0 acknowledged saves lost. With Serverless v2, a tier-0/1 reader scales with the writer, so it can take the full load after failover |
| — | NAT gateway | **Removed** | One per AZ. Each AZ's private route table uses its own NAT, so losing one AZ does not cut the other's egress |
| — | Lambda / API | **Removed** | ENIs in both app subnets. In F1, 713 of 713 requests after the failure succeeded through the surviving AZ |
| — | Marking worker | **Removed** | A crashing worker does not lose submissions. In F3, messages went to the DLQ, the alarm fired in 12.9 s, and a redrive marked all 8 with 0 lost |
| SPOF-1 | **The Region** | **Accepted** | A warm standby in a second Region would roughly double Aurora and NAT (+~$3,400 a year, to ~$790 a month) and add cross-Region replication to run and test. The requirement is to survive the loss of one AZ, which is met without it. Mitigation: AWS Backup vault copies give a restore path. Cross-Region copy (~$10–20 a month) is the first thing to add if the institution wants Region-level recovery |
| SPOF-2 | **KMS customer managed key** | **Accepted** with guards | Every data store is encrypted with one key. KMS itself is multi-AZ, so the risk is *deletion or a policy mistake*, not an outage. Guards: KMS's default 30-day deletion window, CloudTrail logs every KMS call (an alarm on `ScheduleKeyDeletion` is cheap to add), and automatic key rotation is on. **Gap:** the key policy still grants the whole account `kms:*`. Restricting `kms:ScheduleKeyDeletion` and `kms:PutKeyPolicy` to an admin role is the next change |
| SPOF-3 | **Cognito user pool** | **Accepted** | One regional, AWS-managed, multi-AZ pool. If Cognito is down, nobody can sign in, but students already in an exam keep autosaving until their tokens expire (4 h, longer than any exam) |
| SPOF-4 | **Deployment path** (one pipeline; one API function for all routes) | **Accepted** with guards | A bad deploy can break every route at once. Guards: the AWS job `needs` the Floci job, so CI deploys to Floci and runs both walkthroughs before anything reaches AWS. CloudFormation rolls back a failed update. A freeze on deploys during exam weeks is part of the runbook |

The Assignment 2 Cloud Architecture Lab analysis found no single points of failure inside the Region, only 12
"dependency concentration" design risks (Aurora writer, DynamoDB, gateway endpoints, DLQs, workers). Those were
tested in this assignment by F1–F4 ([`../infra/README.md`](../infra/README.md)).

## Change log against Assignment 2

| # | Change | Why (evidence) | Effect |
|---|---|---|---|
| 1 | Aurora 2 × `db.r6g.large` → **Aurora Serverless v2**, 0.5–16 ACU, writer + reader kept (`AuroraInstanceClass=db.serverless`, `ServerlessV2ScalingConfiguration`) | The database sat idle 10 months a year at $500 a month ([cost report §5](../docs/cost-report.md)) | −$3,710 a year. Same 2-AZ failover |
| 2 | Custom metrics: `PutMetricData` per request → **Embedded Metric Format** log lines (`MetricsMode=emf`) | Hidden cost: 11.2 M / 36.8 M API calls a month = $112 / $368, plus NAT traffic | −$2,217 a year. Same metric names and dimensions, so the 8 alarms are unchanged |
| 3 | `ExamStarts` metric: **per-exam dimension removed**; the exam id is logged instead | Every new exam created a new $0.30-a-month metric, and the cost grew every term | Metric count bounded |
| 4 | X-Ray: default sampling → **1 % rule + 1 trace/s** (`AWS::XRay::SamplingRule`) | Default sampled ~15–30 % of requests | −$207 a year |
| 5 | **Provisioned concurrency only in exam windows** (`ProvisionedConcurrency` parameter, 20) | Load test: 57 cold starts and a ~10 s stall at the step-up | Included in the exam-month Lambda line ($18.74 in total); $0 in normal months |
| 6 | **Lambda concurrency headroom** made a pre-exam check (Service Quotas ≥ 1,000; `AlarmApiThrottles`). On Floci the runtime port pool was raised from 10 to 50 | Load test bottleneck 1: 70 % / 90 % 5xx at 15 / 30 VUs, all 12,836 traced to the concurrency limit | 0 % / 0 % / 2.2 % after the fix |
| 7 | **DynamoDB PITR enforced** by `deploy.sh` on Floci (its CloudFormation drops the property) | Found by failure test F2: the restore failed because PITR was off | F2 then restored to the second before the corruption (RPO 2 s) |
| 8 | **Failure runbooks** for AZ loss, data corruption, worker failure and file deletion | Task 3 | [`../infra/`](../infra/README.md): measured RPO ≤ 2 s, RTO ≤ 61 s |
| 9 | Region recommendation: **Mumbai (ap-south-1)** if the brief allowed it | Measured from Bhutan: p50 95 ms against 215 ms; ~4 % cheaper | Documented, not applied (the brief fixes Singapore) |

Net effect: **$12,175 → $6,040 a year**, and **$1,015 → $503 a month** on average. The design moves from over budget
to 50 % of it ([cost report §2](../docs/cost-report.md)).
