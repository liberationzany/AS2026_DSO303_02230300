# Failure scenarios: expected impact, measured RPO/RTO, solution

Targets: **RPO 5 minutes** (at most 5 minutes of acknowledged data may be lost) and **RTO 1 hour** (service restored
within an hour), while surviving the loss of one AZ.

Each test injects a real fault into the deployed Assignment 2 stack on Floci, recovers it with the runbook below,
and measures RPO and RTO. Runner: [`failure_tests.py`](failure_tests.py).

```bash
./assignment-03/infra/run.sh az-loss | answers-corrupt | marker-down | file-deleted | all
```

Each run writes a timestamped transcript to [`../evidence/failure-tests/`](../evidence/failure-tests/).

## Results

| Test | Failure injected | Measured RPO | Measured RTO | Target met |
|---|---|---|---|---|
| F1 AZ loss | Aurora writer in AZ-a fails over; Lambda pinned to AZ-b | **0** (0 acknowledged saves lost) | **10.5 s** (longest gap in traffic) | yes / yes |
| F2 answers corrupted | A faulty release blanks every answer of one exam | **2 s** | **60.5 s** | yes / yes |
| F3 marking worker down | Marker released with a wrong DB port | **0** (0 submissions lost) | **60.9 s** (detection 50.6 s) | yes / yes |
| F4 file deleted | A student's submission is deleted from S3 | **0** (same version and ETag) | **5.3 s** | yes / yes |
| F5 database operator error | `DELETE` on the results table | ≤ 5 min (design) | ~20–40 min (design) | not measurable on Floci, see below |

## F1: loss of one Availability Zone

* **Expected impact.** Everything in AZ-a stops: the Aurora writer, NAT-a and Lambda ENIs in the app-a subnet.
  Requests in flight to AZ-a fail. Students see one or two "saving…" retries. No acknowledged answer may be lost,
  because autosaves go to DynamoDB, which is regional (3 AZs).
* **Measured** ([log](../evidence/failure-tests/az-loss.txt)):
  * The Aurora writer moved from `exam-aurora-a` (ap-southeast-1a) to `exam-aurora-b` in **6.3 s**.
  * Before the failure, 98 of 98 autosaves succeeded; after it, **713 of 713**.
  * The longest gap in traffic was 10.5 s.
  * All 15 attempts kept every acknowledged save.
* **Solution (already in the design).**
  * Reader in AZ-b at promotion tier 0, so failover is automatic.
  * Lambda ENIs in both app subnets, and one NAT per AZ.
  * The SPA retries a failed save on the next 30 s tick.
  * No failback is needed: the old writer rejoins as the reader.

## F2: answers corrupted by a faulty release

* **Expected impact.** Students who reopen the exam see blank answers. Marking would grade empty scripts. The stack
  is healthy, so no alarm fires, and the fault has to be reported or noticed.
* **Measured** ([log](../evidence/failure-tests/answers-corrupt.txt)):
  * 10 attempts were damaged.
  * The table was restored with DynamoDB PITR to the **last good second** (2 s before the fault) into a new table,
    which was ACTIVE after 1 s.
  * Only that exam's 30 items were copied back, so other exams kept their newer writes.
  * The result was checked through the API, and the restore table dropped.
  * 0 attempts still wrong; RTO 60.5 s.
* **Solution.** Keep PITR on, enforced by `deploy.sh` after this test found it off on Floci. Restore to a new
  table, then copy back only the damaged keys, so a restore does not roll back healthy exams. Prevention: the CI
  walkthroughs run before any deploy, and deploys are frozen during exam weeks.

## F3: marking worker failing

* **Expected impact.** Submissions still return `202 marking queued`, but no results are written. Without
  monitoring, nobody would notice until results are due.
* **Measured** ([log](../evidence/failure-tests/marker-down.txt)):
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

## F4: submitted file deleted

* **Expected impact.** The tutor's download returns 404. The student's work appears lost.
* **Measured** ([log](../evidence/failure-tests/file-deleted.txt)):
  * The delete created a delete marker.
  * Removing the marker made the previous version current again: the **same version id and ETag**, so it is
    byte-identical.
  * RTO 5.3 s.
* **Solution (in the design).** Bucket versioning plus KMS. The lifecycle rule expires non-current versions after
  **30 days**, so a deleted file can be recovered this way for 30 days. That covers an accidental delete, but it
  does not by itself hold a deleted submission for the full 5 years. To close that gap, either raise
  `NoncurrentDays` (each extra month of a 40 MB file costs almost nothing in IA), or turn on S3 Object Lock in
  governance mode for the 5-year retention. Object Lock also stops a deliberate purge.

## F5: Aurora operator error (documented, not measured)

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

## Not covered: loss of the whole Region

This is accepted as SPOF-1 in the [architecture](../architecture/README.md). Restoring from AWS Backup in another
Region would take hours, not 1 hour. Meeting the RTO for a Region loss would need a warm standby (~+$3,400 a year).
