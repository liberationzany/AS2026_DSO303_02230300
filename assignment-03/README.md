# Assignment 3: Cost, feasibility and resilience analysis

The online exam platform from [Assignment 2](../assignment-02/README.md) is costed, optimised, load-tested and
failure-tested in **ap-southeast-1 (Singapore)**. It must serve 8,000 students and 3,000-student exam sittings,
and stay within these constraints:
* **Budget:** $1,000 a month averaged over the year.
* **Recovery:** RPO 5 min and RTO 1 h.
* **Availability:** survive the loss of one AZ.
* **Retention:** keep files for 5 years.

This README is the full Assignment 3 report. The same parts also exist as separate files, which the brief asks
for: `architecture/`, `docs/cost-report.md` and `infra/`.

## Contents

0. [Summary and verdict](#summary-and-verdict)
1. [Revised architecture](#1-revised-architecture): diagram, single points of failure, change log (Task 1)
2. [Cost, feasibility and performance report](#2-cost-feasibility-and-performance-report) (Task 2, Task 3 costing and load test)
   * [2.1 Usage profiles](#21-usage-profiles)
   * [2.2 Cost per service](#22-cost-per-service)
   * [2.3 Hidden costs](#23-hidden-costs)
   * [2.4 Top 3 cost components](#24-top-3-cost-components-optimised)
   * [2.5 Service comparisons](#25-service-comparisons-calculator-lines-3237)
   * [2.6 Singapore vs Mumbai](#26-singapore-against-another-region-mumbai-ap-south-1)
   * [2.7 Optimisations](#27-optimisations-applied-with-savings)
   * [2.8 Load test](#28-load-test-bottleneck-found-in-cloudwatch-fixed-re-tested)
   * [2.9 Feasibility verdict](#29-feasibility-verdict)
3. [Failure tests: RPO and RTO](#3-failure-tests-rpo-and-rto) (Task 3)
4. [AWS Pricing Calculator](#4-aws-pricing-calculator)
5. [Demo video](#5-demo-video)
6. [Layout and how to reproduce](#6-layout-and-how-to-reproduce)

## Summary and verdict

| | Assignment 2 as built | After Assignment 3 |
|---|---:|---:|
| Normal month (10 per year) | $951.32 | **$459.86** |
| Exam month (2 per year) | $1,330.72 | **$720.93** |
| Year | $12,174.64 | **$6,040.46** |
| Average month (budget $1,000) | $1,014.55 (**over**) | **$503.37 (50 %)** |
| Cost per student per year (8,000) | $1.52 | **$0.76** |

Prices are from the AWS Pricing Calculator, Singapore, checked **2026-12-06**. AWS Backup is priced at its year-5
steady state.

**Verdict: feasible.** The three optimisations below are what make it feasible. The Assignment 2 design was over
budget, mainly because of a hidden CloudWatch `PutMetricData` cost ($112–$368 a month) and two provisioned Aurora
instances that were idle 10 months a year. After the changes, every month, including exam months, is under $1,000,
and the measured recovery is far inside the targets:

* **Optimisations, −$6,134 a year (50 %):**
  * Aurora Serverless v2: −$3,710.
  * Embedded Metric Format instead of `PutMetricData`: −$2,217.
  * 1 % X-Ray sampling: −$207.
  * All three are applied in the template and code (commit `c2db84e`) and redeployed.
* **Failure tests (4 measured):** worst RPO **2 s** (target 300 s) and worst RTO **61 s** (target 3,600 s).
  AZ loss: 0 saves lost, writer failover in 6.3 s.
* **Load test:** a Lambda concurrency limit caused 70–90 % 5xx. This was proven in CloudWatch: the API's own error
  metric showed 0, and all 12,836 failures traced to the limit. After the fix, failures fell to 0 % / 0 % / 2.2 %.
  Two further bottlenecks (cold starts, Aurora connections) are reasoned out with priced mitigations.
* **Region:** from Bhutan, Mumbai is ~2× closer (p50 95 ms against 215 ms) and ~4 % cheaper. Singapore meets the
  requirements, and Mumbai is recommended if the choice is open.

## Deliverables

| Brief | Section |
|---|---|
| Task 1: revised architecture, SPOFs marked, change log | [1](#1-revised-architecture) |
| Task 2: cost per service (normal and exam month), annual total, cost per student | [2.1–2.2](#22-cost-per-service) |
| Task 2: hidden costs, top 3 components | [2.3](#23-hidden-costs), [2.4](#24-top-3-cost-components-optimised) |
| Task 2: ≥4 service comparisons | [2.5](#25-service-comparisons-calculator-lines-3237) |
| Task 2: Singapore vs another Region, latency from Bhutan | [2.6](#26-singapore-against-another-region-mumbai-ap-south-1) |
| Task 2: feasibility verdict | [Summary](#summary-and-verdict), [2.9](#29-feasibility-verdict) |
| Task 3: both profiles in the calculator + ≥3 optimisations with savings | [2.2](#22-cost-per-service), [2.7](#27-optimisations-applied-with-savings), [4](#4-aws-pricing-calculator) |
| Task 3: failure tests against RPO/RTO, with fixes | [3](#3-failure-tests-rpo-and-rto) |
| Task 3: load test, bottleneck shown in CloudWatch, fixed, re-tested; 2 more reasoned | [2.8](#28-load-test-bottleneck-found-in-cloudwatch-fixed-re-tested) |

## 1. Revised architecture

This is the Assignment 2 platform ([`../assignment-02/architecture/`](../assignment-02/architecture/README.md)) after
the cost, load and failure work in this assignment. The deployable source is still
[`assignment-02/infra/exam-platform.yaml`](../assignment-02/infra/exam-platform.yaml). The changes below are in that
template and its code (commit `c2db84e`), so there is one stack, not a second copy.

Region **ap-southeast-1**, two AZs, budget **$1,000 a month** averaged over the year, **RPO 5 min**, **RTO 1 h**.

### Revised design in the Cloud Architecture Lab

The final, cost-optimised design was built in the Cloud Architecture Lab by importing
[`architecture/cloud-lab/exam-platform-revised.lab.json`](architecture/cloud-lab/exam-platform-revised.lab.json). That file is
generated by [`build_revised_lab_json.py`](architecture/cloud-lab/build_revised_lab_json.py) from the Assignment 2 design, so
the two diagrams share every service and connection. Labels mark what changed in Assignment 3 and the four accepted
single points of failure: SPOF-1 is the Region box, SPOF-2 is KMS, SPOF-3 is Cognito and SPOF-4 is GitHub Actions.
The Aurora label records the single point of failure that is removed, with the failover time measured in F1.

![Revised architecture in the Cloud Architecture Lab](architecture/revised-architecture-cloud-lab.png)

The lab's Analyze view still rates the revised design **Resilient**: Availability 100 %, Resilience 95 %, Fault
tolerance 100 %, Scalability 100 % and Security 85 %, with no critical single points of failure. The cost cuts
removed no redundancy.

![Analyze scorecard of the revised design](architecture/revised-architecture-analyze-scorecard.png)

### Diagram: single points of failure marked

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

### Single points of failure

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
tested in this assignment by F1–F4 ([section 3](#3-failure-tests-rpo-and-rto)).

### Change log against Assignment 2

| # | Change | Why (evidence) | Effect |
|---|---|---|---|
| 1 | Aurora 2 × `db.r6g.large` → **Aurora Serverless v2**, 0.5–16 ACU, writer + reader kept (`AuroraInstanceClass=db.serverless`, `ServerlessV2ScalingConfiguration`) | The database sat idle 10 months a year at $500 a month ([section 2.5](#25-service-comparisons-calculator-lines-3237)) | −$3,710 a year. Same 2-AZ failover |
| 2 | Custom metrics: `PutMetricData` per request → **Embedded Metric Format** log lines (`MetricsMode=emf`) | Hidden cost: 11.2 M / 36.8 M API calls a month = $112 / $368, plus NAT traffic | −$2,217 a year. Same metric names and dimensions, so the 8 alarms are unchanged |
| 3 | `ExamStarts` metric: **per-exam dimension removed**; the exam id is logged instead | Every new exam created a new $0.30-a-month metric, and the cost grew every term | Metric count bounded |
| 4 | X-Ray: default sampling → **1 % rule + 1 trace/s** (`AWS::XRay::SamplingRule`) | Default sampled ~15–30 % of requests | −$207 a year |
| 5 | **Provisioned concurrency only in exam windows** (`ProvisionedConcurrency` parameter, 20) | Load test: 57 cold starts and a ~10 s stall at the step-up | Included in the exam-month Lambda line ($18.74 in total); $0 in normal months |
| 6 | **Lambda concurrency headroom** made a pre-exam check (Service Quotas ≥ 1,000; `AlarmApiThrottles`). On Floci the runtime port pool was raised from 10 to 50 | Load test bottleneck 1: 70 % / 90 % 5xx at 15 / 30 VUs, all 12,836 traced to the concurrency limit | 0 % / 0 % / 2.2 % after the fix |
| 7 | **DynamoDB PITR enforced** by `deploy.sh` on Floci (its CloudFormation drops the property) | Found by failure test F2: the restore failed because PITR was off | F2 then restored to the second before the corruption (RPO 2 s) |
| 8 | **Failure runbooks** for AZ loss, data corruption, worker failure and file deletion | Task 3 | [section 3](#3-failure-tests-rpo-and-rto): measured RPO ≤ 2 s, RTO ≤ 61 s |
| 9 | Region recommendation: **Mumbai (ap-south-1)** if the brief allowed it | Measured from Bhutan: p50 95 ms against 215 ms; ~4 % cheaper | Documented, not applied (the brief fixes Singapore) |

Net effect: **$12,175 → $6,040 a year**, and **$1,015 → $503 a month** on average. The design moves from over budget
to 50 % of it ([section 2.2](#22-cost-per-service)).

## 2. Cost, feasibility and performance report

All prices come from the AWS Pricing Calculator for **Asia Pacific (Singapore), ap-southeast-1**, checked on
**2026-12-06**. Every line is in one calculator estimate (38 lines, labelled `NORMAL month`, `EXAM month`,
`BOTH months`, `BASELINE`, `REGION COMPARISON` or `SERVICE COMPARISON`). The lines are copied into
[`evidence/pricing-calculator/estimate-lines.csv`](evidence/pricing-calculator/estimate-lines.csv).
[`cost_model.py`](docs/cost_model.py) turns them into the tables below
([output](evidence/pricing-calculator/cost-model-output.md)). As a check, the 38 calculator lines add up to $3,043.64, which is the
calculator's own "Monthly cost" for the whole estimate.

### 2.1 Usage profiles

| | Normal month (10 per year) | Exam month (2 per year) |
|---|---|---|
| Users | 300–500 concurrent during the day, 8,000 enrolled students + ~400 staff | Normal traffic **plus** 16 exam sittings × 3,000 students, each sitting starting within 5 minutes |
| API requests (HTTP API, Lambda) | 10.1 M (about one request per 43 s per active user) | 25.3 M (+11.5 M autosaves: 3,000 × 2 h × 120 per hour × 16, plus starts, submits, results) |
| Answer writes (DynamoDB) | 4.4 M writes, 2 M reads | 36 M write units (autosaves are ~3 WRU each), 4 M reads |
| Aurora | Serverless v2, writer + reader, average 1 ACU each | Average 1.8 ACU each; ~8 ACU during the ~80 h of sittings |
| Lambda warm capacity | On demand | Provisioned concurrency 20 on the API alias for ~60 h (each sitting's start window) |
| Edge | 120 GB out, 11 M requests via India edge locations | 250 GB out, 28 M requests |
| Uploads (S3) | 80 GB new per month, kept 5 years (lifecycle Standard → IA 30 d → Glacier IR 180 d → Deep Archive 365 d → delete 1,830 d) | same |
| Email (SES) | 16 k | 56 k (results for 6 exams × 8,000 + submission notices) |

The S3 line is priced at **steady state after 5 years**, the most expensive point of the retention period:
90 GB Standard, 400 GB IA, 480 GB Glacier IR and 3.84 TB Deep Archive. The early years cost less.

### 2.2 Cost per service

#### Optimised architecture (Assignment 3)

| Service | Normal month | Exam month | Year (10 + 2) | Share |
|---|---:|---:|---:|---:|
| Amazon Aurora PostgreSQL (Serverless v2) | $167.76 | $305.79 | $2,289.18 | 37.9 % |
| Amazon VPC: NAT (2 AZs) + 2 public IPv4 | $94.03 | $94.62 | $1,129.54 | 18.7 % |
| AWS Backup (year-5 steady state, see note) | $77.13 | $77.13 | $925.56 | 15.3 % |
| Amazon CloudFront | $29.48 | $67.25 | $429.30 | 7.1 % |
| Amazon S3 (5-year steady state + 80 GB out) | $28.65 | $28.65 | $343.80 | 5.7 % |
| Amazon CloudWatch (EMF metrics, logs, alarms) | $16.44 | $25.89 | $216.18 | 3.6 % |
| AWS WAF | $14.60 | $24.80 | $195.60 | 3.2 % |
| Amazon API Gateway (HTTP API) | $12.50 | $31.63 | $188.26 | 3.1 % |
| Amazon DynamoDB (on-demand + PITR) | $5.83 | $29.94 | $118.18 | 2.0 % |
| AWS KMS | $5.50 | $5.50 | $66.00 | 1.1 % |
| AWS Lambda (arm64) | $1.82 | $18.74 | $55.68 | 0.9 % |
| Amazon SES | $1.60 | $5.60 | $27.20 | 0.5 % |
| Amazon SQS | $1.60 | $1.60 | $19.20 | 0.3 % |
| AWS Secrets Manager | $1.40 | $1.40 | $16.80 | 0.3 % |
| Amazon Route 53 | $0.90 | $0.90 | $10.80 | 0.2 % |
| AWS X-Ray (1 % sampling) | $0.62 | $1.49 | $9.18 | 0.2 % |
| Amazon Cognito (Lite, 8,400 MAU < 10,000 free) | $0.00 | $0.00 | $0.00 | 0 % |
| CloudTrail (management events, first trail) | $0.00 | $0.00 | $0.00 | 0 % |
| **Total** | **$459.86** | **$720.93** | **$6,040.46** | |

* **Average month: $503.37**, which is 50 % of the $1,000 budget. Even an exam month ($721) is $279 under it.
* **Cost per student: $0.76 per year**, or $0.063 per student per month (8,000 students).

**Note on AWS Backup.** The calculator models only the first year of a backup plan: it rejects warm + cold
retention over 365 days, and its year-1 price for the template's plan is $36.71 (line 31). The plan keeps monthly copies for
5 years, so the table uses the **year-5 steady state**. That is 60 monthly copies (DynamoDB: 3 warm × 8 GB × $0.114 +
57 cold × 8 GB × $0.0342; Aurora: 60 × 20 GB × $0.023) plus the daily copies ($30.39) and Aurora continuous backup ($0.81),
for **$77.13** a month. All unit prices come from the calculator's own breakdown of line 31. The +$40.42 is the only
figure in this report that is not a calculator line, and the CSV marks it `derived`.

#### Baseline: the Assignment 2 design as built

| Service | Normal month | Exam month | Year |
|---|---:|---:|---:|
| Aurora 2 × db.r6g.large On-Demand | $499.97 | $499.97 | $5,999.64 |
| CloudWatch (`PutMetricData` on every request, 140 metrics) | $159.03 | $421.37 | $2,433.04 |
| X-Ray default sampling | $17.28 | $21.62 | $216.04 |
| All other services (same as above) | $275.04 | $387.76 | $3,525.92 |
| **Total** | **$951.32** | **$1,330.72** | **$12,174.64** |

The Assignment 2 design averages **$1,014.55 a month**, which is **over** the budget. Every exam month is $331 over.
The optimisation work in section 2.7 cuts the annual bill by **$6,134 (50 %)**.

### 2.3 Hidden costs

These are the charges that a "compute + database" estimate misses:

| Hidden cost | Where it comes from | Monthly (normal / exam) | Note |
|---|---|---|---|
| **CloudWatch `PutMetricData`** | The Assignment 2 code made one API call per metric per request: 11.2 M / 36.8 M calls at $0.01 per 1,000 | **$112 / $368** of API calls | The biggest hidden cost found. The calls also leave the VPC through NAT. Fixed with EMF (section 2.7). |
| Unbounded metric dimension | `ExamStarts` had an `exam` dimension, so every new exam created a new custom metric at $0.30 | grows every term | Dimension removed; the exam id goes in the log line instead |
| **NAT gateway hours** | 2 AZs × 730 h × $0.059 = $86.14 even with no traffic | $86.14 fixed | Processing is only $0.59 / $1.18, because S3 and DynamoDB go through free gateway endpoints |
| Public IPv4 | 2 addresses × 730 h × $0.005 | $7.30 | Charged since 2024 for every public IPv4, including NAT EIPs |
| Data transfer out | CloudFront 120 / 250 GB via India edges; tutor downloads from S3 80 GB × $0.12 | $13.08 / $27.25 + $9.60 | The calculator says to deduct CloudFront's always-free 1 TB and 10 M requests by hand. **Not deducted here**, so CloudFront is over-stated by up to ~$25 a month |
| CloudWatch Logs | 8 / 20 GB ingested at $0.70 per GB | $5.60 / $14.00 | Rises a little with EMF (metrics now travel in logs) but replaces the API calls. Retention 30 days |
| KMS | 1 customer managed key ($1) + ~1.5 M requests ($0.03 per 10 k) | $5.50 | S3 Bucket Keys keep request volume low; without them every upload and download would call KMS |
| **Backups** | AWS Backup daily (35 d) + monthly (5 years) of DynamoDB and Aurora | $36.71 in year 1, **$77.13** by year 5 | Grows every month for 5 years, because nothing is deleted until a copy is 1,830 days old. The calculator prices each backup as a full copy, so this is an upper bound. Aurora snapshots are incremental, and its own 35-day continuous backup is free up to the cluster's size |
| DynamoDB PITR | 5–8 GB at $0.228 per GB-month | ~$1.50 | Included in the DynamoDB line |
| X-Ray | Default rule samples 1 request/s + 5 %, about 15–30 % of all traffic | $17.28 / $21.62 | 1 % rule (section 2.7) |

### 2.4 Top 3 cost components (optimised)

1. **Aurora: $2,289 a year (38 %).** Two Serverless v2 instances are needed for the AZ-loss requirement, and the
   minimum of 0.5 ACU each costs $73 a month even when idle. Exam sittings push it to ~8 ACU.
2. **NAT gateways: $1,130 a year (19 %).** This is almost entirely the fixed hourly charge for one gateway per AZ.
   Section 2.5 shows that replacing them with interface endpoints would cost more.
3. **AWS Backup: $926 a year at year 5 (15 %).** About 40 % of it is the daily AWS Backup copy of DynamoDB ($30.39
   a month), which duplicates the 35-day point-in-time recovery the table already has. The rest is 60 monthly copies.
   Dropping the daily rule for DynamoDB would save ~$365 a year. It is not applied, because the vault copy also
   survives a deleted table or a compromised account, which PITR alone does not.

### 2.5 Service comparisons (calculator lines 32–37)

| Decision | Option A | Option B | Option C | Choice and why |
|---|---|---|---|---|
| **API compute** | Lambda + HTTP API: $1.82 + $12.50 normal, $18.74 + $31.63 exam | ECS Fargate 2 tasks × 1 vCPU / 2 GB 24×7 = $89.96, plus ALB $18.63 = **$108.59** for normal months, and more tasks for exams | EC2 Auto Scaling group: also needs an ALB, patching and AMIs | **Lambda.** It costs ~$14 a normal month, against at least $109. It scales to the 5-minute exam start without capacity planning. Fargate only wins when utilisation stays high all day |
| **Relational database** | Aurora provisioned 2 × db.r6g.large On-Demand: **$499.97** | Same on a 1-year Reserved, No Upfront: **$395.87** (−21 %) | Aurora Serverless v2: **$167.76** normal / **$305.79** exam | **Serverless v2.** $2,289 a year against $4,750 (RI) and $6,000 (On-Demand). The load is idle most of the year with short spikes, which is exactly what per-ACU billing suits. An RI would lock in a size we do not need for 10 months a year |
| **Answer store** | DynamoDB on-demand: $5.83 / $29.94 | Writing autosaves to Aurora | DynamoDB provisioned + auto scaling | **DynamoDB on-demand.** 11.5 M autosaves in an exam month would add write load and ACUs to Aurora. On-demand needs no capacity planning for the 5-minute start |
| **Private egress** | 2 NAT gateways: **$94.03** | 8 interface endpoints × 2 AZs (SQS, KMS, Secrets Manager, Logs, Cognito, SES, X-Ray, STS): **$151.94** | Gateway endpoints (S3, DynamoDB): free, already used | **NAT + gateway endpoints.** The interface endpoints cost $58 a month more for this low-traffic workload. They pay off only if processed traffic exceeds roughly 1 TB a month |
| **Custom metrics** | `PutMetricData` per request: $159.03 / $421.37 | Embedded Metric Format in Lambda logs: $16.44 / $25.89 | | **EMF** (implemented, `MetricsMode=emf`) |
| **Tracing** | X-Ray default sampling: $17.28 / $21.62 | 1 % sampling rule: $0.62 / $1.49 | | **1 %** (implemented as `AWS::XRay::SamplingRule`) |
| **File storage for 5 years** | Everything in S3 Standard: 4.81 TB × $0.025 ≈ **$120** a month at year 5 | Lifecycle tiers (IA → Glacier IR → Deep Archive): **$19.04** storage + $9.60 transfer | | **Lifecycle**, already in the Assignment 2 template |

### 2.6 Singapore against another Region: Mumbai (ap-south-1)

| | Singapore (ap-southeast-1) | Mumbai (ap-south-1) |
|---|---|---|
| Aurora Serverless v2 (normal month, same usage) | $167.76 ($0.10 per ACU-hour) | **$153.16** ($0.09 per ACU-hour), −8.7 % |
| Aurora db.r6g.large On-Demand | $0.313 per hour | $0.295 per hour |
| NAT, 2 AZs + 2 IPv4 (normal month) | $94.03 ($0.059 per hour) | **$89.62** ($0.056 per hour), −4.7 % |
| Estimated year (Aurora and NAT scaled by the measured differences; other lines kept) | $6,040 | ≈ $5,790 (−4 %) |
| **Latency from Bhutan**, TCP connect = one round trip, 30 samples | min 88 ms, **p50 215 ms**, p90 571 ms | min 50 ms, **p50 95 ms**, p90 293 ms |
| Services used here | All available | All available (Cognito, SES, Aurora Serverless v2, HTTP API) |

The latency was measured from a connection in Bhutan (`ipinfo` country BT) to each Region's DynamoDB endpoint
on 2026-12-06 ([evidence](evidence/region-latency/bhutan-to-aws.txt)). Traffic from Bhutan leaves through India,
so Mumbai is about half the round trip of Singapore.

**Assessment.** Mumbai is about 4 % cheaper and roughly twice as close. The difference matters less than the raw RTT
suggests. The SPA and static files come from CloudFront edges in India. A student makes one autosave every 30 s,
and a 215 ms round trip is invisible at that rate. Sign-in and exam start each take a handful of round trips,
about 1 s from Singapore against 0.5 s from Mumbai. The brief fixes Singapore, and it meets the requirements.
**Mumbai is the better choice** if the institution can choose: it costs less, has lower latency, and data stays
closer to Bhutan.

### 2.7 Optimisations applied (with savings)

| # | Change | Where | Normal month | Exam month | Per year |
|---|---|---|---:|---:|---:|
| 1 | Aurora provisioned 2 × db.r6g.large → **Serverless v2** (0.5–16 ACU), writer + reader kept for AZ failover | `exam-platform.yaml` (`AuroraInstanceClass=db.serverless`, `ServerlessV2ScalingConfiguration`) | −$332.21 | −$194.18 | **−$3,710.46** |
| 2 | `PutMetricData` per request → **Embedded Metric Format** log lines; per-exam dimension removed | `app/backend/common.py`, `api.py`, `MetricsMode` parameter | −$142.59 | −$395.48 | **−$2,216.86** |
| 3 | X-Ray default sampling → **1 % rule** (+1 trace/s reservoir) | `AWS::XRay::SamplingRule` | −$16.66 | −$20.13 | **−$206.86** |
| | **Total** | | −$491.46 | −$609.79 | **−$6,134.18 (50 %)** |

These are the Assignment 2 code and template changes in commit `c2db84e`. They were redeployed on Floci and both
walkthroughs passed. Floci keeps `MetricsMode=api`, because it builds no metrics from EMF lines (tested: a valid
EMF line produced 0 metrics).

Further savings that are identified but not applied:

* Deduct CloudFront's always-free tier (1 TB, 10 M requests). This brings the normal month from $29.48 to about $5 (~$300 a year).
* Serve tutor downloads through CloudFront rather than presigned S3 GETs. The data then falls in that free tier, saving $9.60 a month (~$115 a year).
* Cap Aurora at 8 ACU in normal months and raise the cap to 16 only for the exam weeks.
* Move AWS Backup monthly copies to cold storage after 90 days.

### 2.8 Load test: bottleneck found in CloudWatch, fixed, re-tested

**Method** ([`loadtest/loadtest.py`](loadtest/loadtest.py)). Virtual users (VUs) behave like students: each
signs in, starts the same fresh exam, then autosaves continuously with no think time. VUs ramp in stages of
5 → 15 → 30, 30 s each. Without think time, 30 VUs send more requests per second than 900 students on a 30 s timer.
Every request result is written to CloudWatch (`ExamPlatform/LoadTest`, `Requests` by `Result`, 1-second
datapoints). The report is then read **back from CloudWatch**, next to the API's own `ExamPlatform/ApiErrors`.

| Run | 5 VUs | 15 VUs | 30 VUs | API `ApiErrors` | Floci "port pool exhausted" |
|---|---|---|---|---|---|
| **Before** ([log](evidence/load-test/before.txt)) | 2,059 OK, **0 %** failed | 1,551 OK / 3,687 5xx, **70.4 %** failed | 1,015 OK / 9,149 5xx, **90.0 %** failed | **0** | **12,836** |
| **After** ([log](evidence/load-test/after.txt)) | 1,796 OK, **0 %** | 1,363 OK, **0 %** | 1,147 OK / 26 timeouts, **2.2 %** | 0 | **0** |

![CloudWatch before and after](evidence/load-test/cloudwatch-before-after.png)

**Bottleneck 1: Lambda concurrency (proven).** Failures start at the stage where concurrency passes 10. The API
function's own error metric stays at **0**, so the application never saw the failing requests: they were
rejected before the code ran. The emulator's log holds exactly **12,836** "port pool exhausted" lines, which equals
the 3,687 + 9,149 HTTP 5xx in CloudWatch. Floci gives each Lambda container a Runtime API port from a pool. The
pool was 10 ports (`FLOCI_LAMBDA_MAX_PORT=9209`), so at most 10 concurrent executions could run. That is the same
failure as a Lambda **concurrency quota** on AWS. Some new accounts start far below the default 1,000, and a
reserved concurrency set too low would do the same. **Fix:** pool raised to 50 (`9249`) in
`aws-floci-course/docker-compose.yml`. **Re-test:** 0 % failures at 5 and 15 VUs, 2.2 % at 30 VUs, and no port
errors. **On AWS:** confirm *Concurrent executions* ≥ 1,000 in Service Quotas before the first exam, and alarm on
the `Throttles` metric (the template already has `AlarmApiThrottles`).

**Bottleneck 2: cold starts at the step-up (observed, reasoned).** In the "after" run, 57 new execution
environments started at the 30-VU step. Completions nearly stopped for about 10 s (the 65–70 s buckets show 3 and 2
OK requests) while containers initialised. The 26 remaining failures are all client timeouts, not errors. On AWS
a Python cold start with a VPC attachment is shorter, but 3,000 students in 5 minutes produce the same step.
**Fix:** provisioned concurrency on the `live` alias for each exam window (`ProvisionedConcurrency` parameter, 20
environments ≈ 300 requests per second at 60 ms; included in the exam-month Lambda line). Also open the exam a few
minutes before the official start so the burst spreads out.

**Bottleneck 3: Aurora connections and the start path (reasoned).** Every exam start reads the exam from Aurora and
inserts an attempt row, and every Lambda environment holds its own connection. 3,000 starts in 5 minutes is only
~10 per second. However, if the API scales to hundreds of environments, it can exhaust `max_connections`, which
for Serverless v2 follows the ACU range, and it adds ACUs (cost). **Mitigations:**
* Keep autosave off Aurora (already DynamoDB).
* Cache the exam's questions in the Lambda environment (they do not change during a sitting).
* Cap API concurrency with reserved concurrency.
* Put **RDS Proxy** in front of Aurora if `DatabaseConnections` approaches the limit.

The marking workers already have reserved concurrency 20 for the same reason.

Other limits checked against the peak:
* Cognito's authentication quota defaults to 120 requests per second, against a peak of about 10–30 sign-ins per second.
* SES sending is throttled by the notifier's reserved concurrency of 5. Request a production sending quota before results release.
* API Gateway's default 10,000 requests per second is far above the ~100 autosaves per second from 3,000 students.

### 2.9 Feasibility verdict

**Feasible, with margin.**
* **Budget.** The optimised design averages **$503 a month** ($6,040 a year, with backups at their year-5 peak).
  That is 50 % of the $1,000 budget, and the most expensive exam month ($721) is still inside it. The Assignment 2
  design as built averages $1,015 and is over budget, with every exam month at $1,331. The three optimisations
  are therefore required, not optional.
* **Resilience.** The four failure tests ([infra](#3-failure-tests-rpo-and-rto)) meet the targets. Measured RPO was at most 2 s
  against 5 minutes, and RTO at most 61 s against 1 hour.
* **Retention.** 5-year file retention costs about $29 a month at steady state, thanks to lifecycle tiers.
* **Peak.** The load test found the one hard limit, Lambda concurrency. It was fixed, and the remaining risks
  (cold starts, Aurora connections) have priced mitigations.
* **Not covered by the budget: the loss of the whole Region.** A warm standby in a second Region would roughly
  double Aurora and NAT costs. Cross-Region backup copies (~$10–20 a month) would give a restore path measured in
  hours, so they do **not** meet the 1-hour RTO. This is accepted and recorded as a risk in the
  [architecture](#1-revised-architecture).

## 3. Failure tests: RPO and RTO

Targets: **RPO 5 minutes** (at most 5 minutes of acknowledged data may be lost) and **RTO 1 hour** (service restored
within an hour), while surviving the loss of one AZ.

Each test injects a real fault into the deployed Assignment 2 stack on Floci, recovers it with the runbook below,
and measures RPO and RTO. Runner: [`failure_tests.py`](infra/failure_tests.py).

```bash
./assignment-03/infra/run.sh az-loss | answers-corrupt | marker-down | file-deleted | all
```

Each run writes a timestamped transcript to [`evidence/failure-tests`](evidence/failure-tests).

### Results

| Test | Failure injected | Measured RPO | Measured RTO | Target met |
|---|---|---|---|---|
| F1 AZ loss | Aurora writer in AZ-a fails over; Lambda pinned to AZ-b | **0** (0 acknowledged saves lost) | **10.5 s** (longest gap in traffic) | yes / yes |
| F2 answers corrupted | A faulty release blanks every answer of one exam | **2 s** | **60.5 s** | yes / yes |
| F3 marking worker down | Marker released with a wrong DB port | **0** (0 submissions lost) | **60.9 s** (detection 50.6 s) | yes / yes |
| F4 file deleted | A student's submission is deleted from S3 | **0** (same version and ETag) | **5.3 s** | yes / yes |
| F5 database operator error | `DELETE` on the results table | ≤ 5 min (design) | ~20–40 min (design) | not measurable on Floci, see below |

### F1: loss of one Availability Zone

* **Expected impact.** Everything in AZ-a stops: the Aurora writer, NAT-a and Lambda ENIs in the app-a subnet.
  Requests in flight to AZ-a fail. Students see one or two "saving…" retries. No acknowledged answer may be lost,
  because autosaves go to DynamoDB, which is regional (3 AZs).
* **Measured** ([log](evidence/failure-tests/az-loss.txt)):
  * The Aurora writer moved from `exam-aurora-a` (ap-southeast-1a) to `exam-aurora-b` in **6.3 s**.
  * Before the failure, 98 of 98 autosaves succeeded; after it, **713 of 713**.
  * The longest gap in traffic was 10.5 s.
  * All 15 attempts kept every acknowledged save.
* **Solution (already in the design).**
  * Reader in AZ-b at promotion tier 0, so failover is automatic.
  * Lambda ENIs in both app subnets, and one NAT per AZ.
  * The SPA retries a failed save on the next 30 s tick.
  * No failback is needed: the old writer rejoins as the reader.

### F2: answers corrupted by a faulty release

* **Expected impact.** Students who reopen the exam see blank answers. Marking would grade empty scripts. The stack
  is healthy, so no alarm fires, and the fault has to be reported or noticed.
* **Measured** ([log](evidence/failure-tests/answers-corrupt.txt)):
  * 10 attempts were damaged.
  * The table was restored with DynamoDB PITR to the **last good second** (2 s before the fault) into a new table,
    which was ACTIVE after 1 s.
  * Only that exam's 30 items were copied back, so other exams kept their newer writes.
  * The result was checked through the API, and the restore table dropped.
  * 0 attempts still wrong; RTO 60.5 s.
* **Solution.** Keep PITR on, enforced by `deploy.sh` after this test found it off on Floci. Restore to a new
  table, then copy back only the damaged keys, so a restore does not roll back healthy exams. Prevention: the CI
  walkthroughs run before any deploy, and deploys are frozen during exam weeks.

### F3: marking worker failing

* **Expected impact.** Submissions still return `202 marking queued`, but no results are written. Without
  monitoring, nobody would notice until results are due.
* **Measured** ([log](evidence/failure-tests/marker-down.txt)):
  * 8 exams were submitted while the worker was broken.
  * All 8 messages reached the DLQ after 5 failed receives (36.4 s; the visibility timeout was shortened to 5 s for
    the test).
  * The `exam-marking-dlq-not-empty` alarm reached ALARM 12.9 s later, and SNS paged ops.
  * Recovery: the configuration was rolled back and the DLQ redriven (`start-message-move-task`).
  * All 8 results were written 6.1 s later, and **0 submissions were lost**.
* **Solution (in the design).** The SQS buffer, maxReceiveCount 5, the DLQ alarm, the redrive runbook, and reserved
  concurrency so the retries cannot overload Aurora. **On AWS** the detection time is longer: up to 5 × 180 s of
  visibility timeout before a message reaches the DLQ. Add an alarm on the age of the oldest message in the marking
  queue (> 10 min) to catch it sooner.

### F4: submitted file deleted

* **Expected impact.** The tutor's download returns 404. The student's work appears lost.
* **Measured** ([log](evidence/failure-tests/file-deleted.txt)):
  * The delete created a delete marker.
  * Removing the marker made the previous version current again: the **same version id and ETag**, so it is
    byte-identical.
  * RTO 5.3 s.
* **Solution (in the design).** Bucket versioning plus KMS. The lifecycle rule expires non-current versions after
  **30 days**, so a deleted file can be recovered this way for 30 days. That covers an accidental delete, but it
  does not by itself hold a deleted submission for the full 5 years. To close that gap, either raise
  `NoncurrentDays` (each extra month of a 40 MB file costs almost nothing in IA), or turn on S3 Object Lock in
  governance mode for the 5-year retention. Object Lock also stops a deliberate purge.

### F5: Aurora operator error (documented, not measured)

* **Expected impact.** A mistaken `DELETE FROM results` removes marks. The API keeps working but shows missing
  results.
* **Solution.** Aurora keeps 35 days of continuous backup.
  1. `restore-db-cluster-to-point-in-time` to the minute before the statement, into a new cluster. RPO ≤ 5 min.
  2. Add an instance and wait for it (about 10–20 minutes on AWS for a small cluster).
  3. `COPY` the affected rows back into the live cluster.
  4. Delete the restore cluster.

  Total ~20–40 minutes, which is inside the 1-hour RTO. AWS Backup's daily vault copy is the fallback if the
  cluster itself is deleted.
* **Why it is not measured here.** Floci creates the restored cluster in about 5 s, but copies the cluster's
  **current** data rather than the data at the requested time. A measured RPO would therefore be meaningless. F2
  measures the same pattern (restore to a point in time, then copy back) on DynamoDB, where Floci restores real
  historical data.

### Not covered: loss of the whole Region

This is accepted as SPOF-1 in the [architecture](#1-revised-architecture). Restoring from AWS Backup in another
Region would take hours, not 1 hour. Meeting the RTO for a Region loss would need a warm standby (~+$3,400 a year).

## 4. AWS Pricing Calculator

* **Shared estimate:** <https://calculator.aws/#/estimate?id=e6b5962af127e6a2fa11a70d21547ca27feb1998>
  (one estimate with all 38 lines, $3,043.64 a month)
* **Calculator export:** [CSV](evidence/pricing-calculator/aws-calculator-export.csv) and
  [PDF](evidence/pricing-calculator/aws-calculator-export.pdf), exported from that estimate
* **Lines as recorded** (service, Region, monthly cost, description): [`evidence/pricing-calculator/estimate-lines.csv`](evidence/pricing-calculator/estimate-lines.csv).
  They add up to the estimate's total of $3,043.64 a month.
* **Totals:** [`docs/cost_model.py`](docs/cost_model.py) computes them, with [its output](evidence/pricing-calculator/cost-model-output.md).

Screenshots of the saved estimate: the summary, then all 38 lines.

![AWS Pricing Calculator estimate summary: $3,043.64 a month](evidence/pricing-calculator/aws-calculator-estimate-summary.png)

<details>
<summary>All 38 lines of the estimate (screenshot)</summary>

![All 38 lines of the AWS Pricing Calculator estimate](evidence/pricing-calculator/aws-calculator-estimate-full.png)

</details>

How the lines are labelled:

| Label | Meaning |
|---|---|
| `NORMAL month` / `EXAM month` | The optimised design, one profile each |
| `BOTH months` | Fixed costs, the same in either profile |
| `BASELINE` | The Assignment 2 design as built |
| `SERVICE COMPARISON` / `REGION COMPARISON` | Alternatives |

## 5. Demo video

_Link to be added._ The brief asks for at most 5 minutes, in your own voice, **showing one failure test and the load
test**. Suggested script:
1. (0:00–0:40) The summary table and verdict on this page, then the revised Cloud Architecture Lab design with its SPOF
   labels.
2. (0:40–1:20) The calculator estimate: normal and exam lines, and the baseline against the optimised Aurora and
   CloudWatch lines.
3. (1:20–3:00) **Load test, live:** `./assignment-03/loadtest/run.sh demo --stages 5,15 --seconds 20`. Then show the
   CloudWatch before/after chart and explain the proof: 12,836 = 3,687 + 9,149 port-pool errors, and the API's own
   `ApiErrors` = 0.
4. (3:00–4:15) **Failure test, live:** `./assignment-03/infra/run.sh file-deleted`, which takes about 10 s and shows
   the 404, the recovery and the identical ETag. Then show the F1–F4 RPO/RTO table.
5. (4:15–5:00) Close on the three optimisations, the $503 a month result, and the Mumbai recommendation.

## 6. Layout and how to reproduce

### Layout

```
assignment-03/
├── README.md                      this page
├── architecture/README.md         revised diagram, SPOFs, change log
├── docs/cost-report.md            Task 2 + optimisations + load test write-up
├── docs/cost_model.py             calculator lines → tables
├── infra/                         failure tests (failure_tests.py, run.sh) and the scenarios write-up
├── loadtest/                      loadtest.py, run.sh, chart.py (CloudWatch → PNG)
└── evidence/
    ├── pricing-calculator/        calculator lines (CSV), model output
    ├── load-test/                 before/after transcripts, JSON, CloudWatch chart
    ├── failure-tests/             F1–F4 transcripts
    └── region-latency/            Bhutan → AWS Regions round-trip times
```

### Reproduce (Floci)

```bash
./aws-floci-course/scripts/setup/floci-up.sh          # emulator (Lambda pool 50; FLOCI_LAMBDA_MAX_PORT=9209 reproduces "before")
./assignment-02/scripts/deploy.sh                     # stack, with the Assignment 3 changes
./assignment-03/loadtest/run.sh after --stages 5,15,30 --seconds 30
python assignment-03/loadtest/chart.py                # needs both before.json and after.json
./assignment-03/infra/run.sh all                      # F1-F4
python assignment-03/docs/cost_model.py               # cost tables
```

On AWS, the same stack deploys with `TARGET=aws ./assignment-02/scripts/deploy.sh`. There it uses Serverless v2,
EMF metrics and the X-Ray rule from the template defaults. The Floci differences are listed in the
[Assignment 2 README](../assignment-02/README.md#floci-and-aws-differences).
