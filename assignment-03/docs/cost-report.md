# Cost, feasibility and performance report

All prices come from the AWS Pricing Calculator for **Asia Pacific (Singapore), ap-southeast-1**, checked on
**2026-12-06**. Every line is in one calculator estimate (38 lines, labelled `NORMAL month`, `EXAM month`,
`BOTH months`, `BASELINE`, `REGION COMPARISON` or `SERVICE COMPARISON`). The lines are copied into
[`../evidence/pricing-calculator/estimate-lines.csv`](../evidence/pricing-calculator/estimate-lines.csv).
[`cost_model.py`](cost_model.py) turns them into the tables below
([output](../evidence/pricing-calculator/cost-model-output.md)). As a check, the 38 calculator lines add up to $3,043.64, which is the
calculator's own "Monthly cost" for the whole estimate.

Shared estimate: <https://calculator.aws/#/estimate?id=e6b5962af127e6a2fa11a70d21547ca27feb1998> ·
export: [CSV](../evidence/pricing-calculator/aws-calculator-export.csv),
[PDF](../evidence/pricing-calculator/aws-calculator-export.pdf) ·
[screenshot of all 38 lines](../evidence/pricing-calculator/aws-calculator-estimate-full.png).

![AWS Pricing Calculator estimate summary](../evidence/pricing-calculator/aws-calculator-estimate-summary.png)

## 1. Usage profiles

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

## 2. Cost per service

### Optimised architecture (Assignment 3)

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

### Baseline: the Assignment 2 design as built

| Service | Normal month | Exam month | Year |
|---|---:|---:|---:|
| Aurora 2 × db.r6g.large On-Demand | $499.97 | $499.97 | $5,999.64 |
| CloudWatch (`PutMetricData` on every request, 140 metrics) | $159.03 | $421.37 | $2,433.04 |
| X-Ray default sampling | $17.28 | $21.62 | $216.04 |
| All other services (same as above) | $275.04 | $387.76 | $3,525.92 |
| **Total** | **$951.32** | **$1,330.72** | **$12,174.64** |

The Assignment 2 design averages **$1,014.55 a month**, which is **over** the budget. Every exam month is $331 over.
The optimisation work in section 7 cuts the annual bill by **$6,134 (50 %)**.

## 3. Hidden costs

These are the charges that a "compute + database" estimate misses:

| Hidden cost | Where it comes from | Monthly (normal / exam) | Note |
|---|---|---|---|
| **CloudWatch `PutMetricData`** | The Assignment 2 code made one API call per metric per request: 11.2 M / 36.8 M calls at $0.01 per 1,000 | **$112 / $368** of API calls | The biggest hidden cost found. The calls also leave the VPC through NAT. Fixed with EMF (section 7). |
| Unbounded metric dimension | `ExamStarts` had an `exam` dimension, so every new exam created a new custom metric at $0.30 | grows every term | Dimension removed; the exam id goes in the log line instead |
| **NAT gateway hours** | 2 AZs × 730 h × $0.059 = $86.14 even with no traffic | $86.14 fixed | Processing is only $0.59 / $1.18, because S3 and DynamoDB go through free gateway endpoints |
| Public IPv4 | 2 addresses × 730 h × $0.005 | $7.30 | Charged since 2024 for every public IPv4, including NAT EIPs |
| Data transfer out | CloudFront 120 / 250 GB via India edges; tutor downloads from S3 80 GB × $0.12 | $13.08 / $27.25 + $9.60 | The calculator says to deduct CloudFront's always-free 1 TB and 10 M requests by hand. **Not deducted here**, so CloudFront is over-stated by up to ~$25 a month |
| CloudWatch Logs | 8 / 20 GB ingested at $0.70 per GB | $5.60 / $14.00 | Rises a little with EMF (metrics now travel in logs) but replaces the API calls. Retention 30 days |
| KMS | 1 customer managed key ($1) + ~1.5 M requests ($0.03 per 10 k) | $5.50 | S3 Bucket Keys keep request volume low; without them every upload and download would call KMS |
| **Backups** | AWS Backup daily (35 d) + monthly (5 years) of DynamoDB and Aurora | $36.71 in year 1, **$77.13** by year 5 | Grows every month for 5 years, because nothing is deleted until a copy is 1,830 days old. The calculator prices each backup as a full copy, so this is an upper bound. Aurora snapshots are incremental, and its own 35-day continuous backup is free up to the cluster's size |
| DynamoDB PITR | 5–8 GB at $0.228 per GB-month | ~$1.50 | Included in the DynamoDB line |
| X-Ray | Default rule samples 1 request/s + 5 %, about 15–30 % of all traffic | $17.28 / $21.62 | 1 % rule (section 7) |

## 4. Top 3 cost components (optimised)

1. **Aurora: $2,289 a year (38 %).** Two Serverless v2 instances are needed for the AZ-loss requirement, and the
   minimum of 0.5 ACU each costs $73 a month even when idle. Exam sittings push it to ~8 ACU.
2. **NAT gateways: $1,130 a year (19 %).** This is almost entirely the fixed hourly charge for one gateway per AZ.
   Section 5 shows that replacing them with interface endpoints would cost more.
3. **AWS Backup: $926 a year at year 5 (15 %).** About 40 % of it is the daily AWS Backup copy of DynamoDB ($30.39
   a month), which duplicates the 35-day point-in-time recovery the table already has. The rest is 60 monthly copies.
   Dropping the daily rule for DynamoDB would save ~$365 a year. It is not applied, because the vault copy also
   survives a deleted table or a compromised account, which PITR alone does not.

## 5. Service comparisons (calculator lines 32–37)

| Decision | Option A | Option B | Option C | Choice and why |
|---|---|---|---|---|
| **API compute** | Lambda + HTTP API: $1.82 + $12.50 normal, $18.74 + $31.63 exam | ECS Fargate 2 tasks × 1 vCPU / 2 GB 24×7 = $89.96, plus ALB $18.63 = **$108.59** for normal months, and more tasks for exams | EC2 Auto Scaling group: also needs an ALB, patching and AMIs | **Lambda.** It costs ~$14 a normal month, against at least $109. It scales to the 5-minute exam start without capacity planning. Fargate only wins when utilisation stays high all day |
| **Relational database** | Aurora provisioned 2 × db.r6g.large On-Demand: **$499.97** | Same on a 1-year Reserved, No Upfront: **$395.87** (−21 %) | Aurora Serverless v2: **$167.76** normal / **$305.79** exam | **Serverless v2.** $2,289 a year against $4,750 (RI) and $6,000 (On-Demand). The load is idle most of the year with short spikes, which is exactly what per-ACU billing suits. An RI would lock in a size we do not need for 10 months a year |
| **Answer store** | DynamoDB on-demand: $5.83 / $29.94 | Writing autosaves to Aurora | DynamoDB provisioned + auto scaling | **DynamoDB on-demand.** 11.5 M autosaves in an exam month would add write load and ACUs to Aurora. On-demand needs no capacity planning for the 5-minute start |
| **Private egress** | 2 NAT gateways: **$94.03** | 8 interface endpoints × 2 AZs (SQS, KMS, Secrets Manager, Logs, Cognito, SES, X-Ray, STS): **$151.94** | Gateway endpoints (S3, DynamoDB): free, already used | **NAT + gateway endpoints.** The interface endpoints cost $58 a month more for this low-traffic workload. They pay off only if processed traffic exceeds roughly 1 TB a month |
| **Custom metrics** | `PutMetricData` per request: $159.03 / $421.37 | Embedded Metric Format in Lambda logs: $16.44 / $25.89 | | **EMF** (implemented, `MetricsMode=emf`) |
| **Tracing** | X-Ray default sampling: $17.28 / $21.62 | 1 % sampling rule: $0.62 / $1.49 | | **1 %** (implemented as `AWS::XRay::SamplingRule`) |
| **File storage for 5 years** | Everything in S3 Standard: 4.81 TB × $0.025 ≈ **$120** a month at year 5 | Lifecycle tiers (IA → Glacier IR → Deep Archive): **$19.04** storage + $9.60 transfer | | **Lifecycle**, already in the Assignment 2 template |

## 6. Singapore against another Region: Mumbai (ap-south-1)

| | Singapore (ap-southeast-1) | Mumbai (ap-south-1) |
|---|---|---|
| Aurora Serverless v2 (normal month, same usage) | $167.76 ($0.10 per ACU-hour) | **$153.16** ($0.09 per ACU-hour), −8.7 % |
| Aurora db.r6g.large On-Demand | $0.313 per hour | $0.295 per hour |
| NAT, 2 AZs + 2 IPv4 (normal month) | $94.03 ($0.059 per hour) | **$89.62** ($0.056 per hour), −4.7 % |
| Estimated year (Aurora and NAT scaled by the measured differences; other lines kept) | $6,040 | ≈ $5,790 (−4 %) |
| **Latency from Bhutan**, TCP connect = one round trip, 30 samples | min 88 ms, **p50 215 ms**, p90 571 ms | min 50 ms, **p50 95 ms**, p90 293 ms |
| Services used here | All available | All available (Cognito, SES, Aurora Serverless v2, HTTP API) |

The latency was measured from a connection in Bhutan (`ipinfo` country BT) to each Region's DynamoDB endpoint
on 2026-12-06 ([evidence](../evidence/region-latency/bhutan-to-aws.txt)). Traffic from Bhutan leaves through India,
so Mumbai is about half the round trip of Singapore.

**Assessment.** Mumbai is about 4 % cheaper and roughly twice as close. The difference matters less than the raw RTT
suggests. The SPA and static files come from CloudFront edges in India. A student makes one autosave every 30 s,
and a 215 ms round trip is invisible at that rate. Sign-in and exam start each take a handful of round trips,
about 1 s from Singapore against 0.5 s from Mumbai. The brief fixes Singapore, and it meets the requirements.
**Mumbai is the better choice** if the institution can choose: it costs less, has lower latency, and data stays
closer to Bhutan.

## 7. Optimisations applied (with savings)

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

## 8. Load test: bottleneck found in CloudWatch, fixed, re-tested

**Method** ([`../loadtest/loadtest.py`](../loadtest/loadtest.py)). Virtual users (VUs) behave like students: each
signs in, starts the same fresh exam, then autosaves continuously with no think time. VUs ramp in stages of
5 → 15 → 30, 30 s each. Without think time, 30 VUs send more requests per second than 900 students on a 30 s timer.
Every request result is written to CloudWatch (`ExamPlatform/LoadTest`, `Requests` by `Result`, 1-second
datapoints). The report is then read **back from CloudWatch**, next to the API's own `ExamPlatform/ApiErrors`.

| Run | 5 VUs | 15 VUs | 30 VUs | API `ApiErrors` | Floci "port pool exhausted" |
|---|---|---|---|---|---|
| **Before** ([log](../evidence/load-test/before.txt)) | 2,059 OK, **0 %** failed | 1,551 OK / 3,687 5xx, **70.4 %** failed | 1,015 OK / 9,149 5xx, **90.0 %** failed | **0** | **12,836** |
| **After** ([log](../evidence/load-test/after.txt)) | 1,796 OK, **0 %** | 1,363 OK, **0 %** | 1,147 OK / 26 timeouts, **2.2 %** | 0 | **0** |

![CloudWatch before and after](../evidence/load-test/cloudwatch-before-after.png)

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

## 9. Feasibility verdict

**Feasible, with margin.**
* **Budget.** The optimised design averages **$503 a month** ($6,040 a year, with backups at their year-5 peak).
  That is 50 % of the $1,000 budget, and the most expensive exam month ($721) is still inside it. The Assignment 2
  design as built averages $1,015 and is over budget, with every exam month at $1,331. The three optimisations
  are therefore required, not optional.
* **Resilience.** The four failure tests ([infra](../infra/README.md)) meet the targets. Measured RPO was at most 2 s
  against 5 minutes, and RTO at most 61 s against 1 hour.
* **Retention.** 5-year file retention costs about $29 a month at steady state, thanks to lifecycle tiers.
* **Peak.** The load test found the one hard limit, Lambda concurrency. It was fixed, and the remaining risks
  (cold starts, Aurora connections) have priced mitigations.
* **Not covered by the budget: the loss of the whole Region.** A warm standby in a second Region would roughly
  double Aurora and NAT costs. Cross-Region backup copies (~$10–20 a month) would give a restore path measured in
  hours, so they do **not** meet the 1-hour RTO. This is accepted and recorded as a risk in the
  [architecture](../architecture/README.md).
