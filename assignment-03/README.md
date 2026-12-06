# Assignment 3: Cost, feasibility and resilience analysis

The online exam platform from [Assignment 2](../assignment-02/README.md) is costed, optimised, load-tested and
failure-tested in **ap-southeast-1 (Singapore)**. It must serve 8,000 students and 3,000-student exam sittings,
and stay within these constraints:
* **Budget:** $1,000 a month averaged over the year.
* **Recovery:** RPO 5 min and RTO 1 h.
* **Availability:** survive the loss of one AZ.
* **Retention:** keep files for 5 years.

## Summary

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

| Brief | Where |
|---|---|
| Task 1: revised architecture, SPOFs marked, change log | [`architecture/README.md`](architecture/README.md) |
| Task 2: cost per service (normal and exam month), annual total, cost per student, hidden costs, top 3, ≥4 comparisons, Singapore vs Mumbai with Bhutan latency, verdict | [`docs/cost-report.md`](docs/cost-report.md) §1–6, §9 |
| Task 3: both profiles in the calculator + optimisations with savings | [`docs/cost-report.md`](docs/cost-report.md) §2, §7; [`evidence/pricing-calculator/`](evidence/pricing-calculator/) |
| Task 3: failure tests against RPO/RTO, with fixes | [`infra/README.md`](infra/README.md), [`evidence/failure-tests/`](evidence/failure-tests/) |
| Task 3: load test, bottleneck shown in CloudWatch, fixed, re-tested; 2 more bottlenecks reasoned | [`docs/cost-report.md`](docs/cost-report.md) §8, [`evidence/load-test/`](evidence/load-test/) |

## AWS Pricing Calculator

* **Shared estimate:** _link to be added_ (one estimate with all 38 lines)
* **Calculator export:** _to be added to `evidence/pricing-calculator/`_
* **Lines as recorded** (service, Region, monthly cost, description): [`evidence/pricing-calculator/estimate-lines.csv`](evidence/pricing-calculator/estimate-lines.csv).
  They add up to the estimate's total of $3,043.64 a month.
* **Totals:** [`docs/cost_model.py`](docs/cost_model.py) computes them, with [its output](evidence/pricing-calculator/cost-model-output.md).

How the lines are labelled:

| Label | Meaning |
|---|---|
| `NORMAL month` / `EXAM month` | The optimised design, one profile each |
| `BOTH months` | Fixed costs, the same in either profile |
| `BASELINE` | The Assignment 2 design as built |
| `SERVICE COMPARISON` / `REGION COMPARISON` | Alternatives |

## Demo video (≤ 5 min)

_Link to be added._ Suggested script:
1. Summary table and verdict (this page).
2. The calculator estimate.
3. The CloudWatch before/after chart and the 12,836 = 3,687 + 9,149 proof.
4. Run `./infra/run.sh file-deleted` live (≈10 s).
5. The SPOF table.

## Layout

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

## Reproduce (Floci)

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
