# Walkthroughs

Each step names the service that does the work. The numbers in brackets are the step numbers on the
Cloud Architecture Lab canvas. The measured timings come from the deployed stack on Floci
(`scripts/simulate.sh`, logs in [`evidence/aws-deployment/`](../evidence/aws-deployment/)).

## Walkthrough 1: a student opens an exam and answers autosave

```mermaid
sequenceDiagram
  participant B as Browser (SPA)
  participant E as Route 53 / WAF / CloudFront
  participant G as API Gateway (JWT)
  participant L as API Lambda (AZ-a or AZ-b)
  participant D as DynamoDB exam-answers
  participant A as Aurora PostgreSQL
  participant Q as SQS marking
  participant M as Marker Lambda
  B->>E: GET / (SPA from S3 via OAC, cached)
  B->>G: POST /api/auth/login → Cognito tokens
  B->>G: POST /api/exams/{id}/start
  G->>L: invoke (token verified by authorizer)
  L->>A: read exam + questions, insert attempt row
  L->>D: PutItem META (deadline, owner)
  L-->>B: questions + any saved answers
  loop every 30 s while answers changed
    B->>G: PUT /api/attempts/{id}/answers
    G->>L: invoke
    L->>D: ownership + deadline check, BatchWrite Q#nnn items
    L-->>B: 200 saved n
  end
  B->>G: POST /api/attempts/{id}/submit
  L->>Q: SendMessage(attemptId)
  L-->>B: 202 marking queued
  Q->>M: event source mapping (batch 10)
  M->>D: read answers
  M->>A: upsert result (auto-marked MCQ, short answers flagged for review)
```

1. **DNS and edge [1–3]:** Route 53 resolves `exams.example.edu` to CloudFront. WAF checks the request against
   the managed rule groups, and CloudFront serves the SPA from the private S3 bucket.
2. **Sign-in:** `POST /api/auth/login` goes to Cognito (`USER_PASSWORD_AUTH`). The access token carries the
   user's group (Students).
3. **Start [4–7]:** CloudFront forwards `/api/*` uncached to the HTTP API. The JWT authorizer validates the
   token, and the API Lambda (ENIs in both app subnets) reads the exam from Aurora. It then writes the
   attempt's META item (owner, deadline) to DynamoDB through the gateway endpoint, so no NAT is used.
   The response includes any answers already saved, which is how a crashed browser recovers.
4. **Autosave (every 30 s) [9]:** the SPA sends only the changed answers. The Lambda checks that the caller
   owns the attempt and that the deadline (plus 60 s grace) has not passed, then writes one item per
   question. Aurora is not touched, so autosave cost and latency stay flat at peak. If a save fails, the
   SPA keeps the answers and retries on the next tick.
5. **Submit [9–11]:** the Lambda puts a message on the marking queue and returns 202. The marker Lambdas
   (both AZs, reserved concurrency 20) auto-mark MCQs, flag short answers for review and write the result
   to Aurora. After five failed attempts a message moves to the DLQ, and the DLQ alarm pages ops.
6. **Release:** a tutor releases results. One message per student goes to the notify queue, and the notifier
   sends an SES email.

Measured on Floci: start in 53 ms, autosaves in 33–38 ms, all four answers restored after a simulated
browser crash, result written 7.2 s after submit, and the email sent 6.0 s after release.
Cloud Architecture Lab: HTTP 202 in 14 steps ([image](../evidence/cloud-architecture-lab/02-walkthrough1-autosave-simulation.png)).

## Walkthrough 2: a student uploads a 40 MB assignment and the tutor is notified

```mermaid
sequenceDiagram
  participant B as Browser
  participant L as API Lambda
  participant S as S3 exam-uploads (KMS, versioned)
  participant Q as SQS submission-events
  participant P as Submission Lambda
  participant A as Aurora
  participant E as SES
  B->>L: POST /api/uploads {fileName, size 40 MB, course}
  L-->>B: presigned PUT URL (15 min, PDF/ZIP only, 50 MB max)
  B->>S: PUT 40 MB directly (progress bar)
  S->>Q: s3:ObjectCreated (prefix submissions/)
  Q->>P: event source mapping (batch 5)
  P->>S: HeadObject: size and type re-checked
  P->>A: INSERT submission row
  P->>E: SendEmail to the course tutor (via NAT in its own AZ)
```

1. **Request a URL:** the API Lambda rejects anything that is not PDF or ZIP, or is over 50 MB, with 400. It then
   returns a presigned `PUT` to `submissions/{course}/{student}/sub-<id>.<ext>`, valid for 15 minutes.
2. **Upload [20]:** the browser sends the 40 MB file straight to S3, so API Gateway's 10 MB payload limit and
   Lambda's 6 MB limit never apply and no compute is billed while bytes move. The bucket's default
   encryption (KMS with bucket key) and versioning apply automatically.
3. **Event [21–23]:** S3 sends `ObjectCreated` to the submission-events queue rather than straight to Lambda,
   so a burst of end-of-deadline uploads queues safely and failures retry, then go to the DLQ.
4. **Process [24–28]:** the submission Lambda re-checks size and extension with `HeadObject`, because a
   presigned URL cannot enforce the size. It records the submission in Aurora and emails the course tutor
   through SES. The NAT gateway in the Lambda's own AZ provides the route out.
5. **Retention:** the lifecycle rule moves the object to IA after 30 days, Glacier IR after 180 days and Deep
   Archive after 365 days, and deletes it after 1,830 days (5 years).

Measured on Floci: URL issued in 60 ms, 60 MB and `.exe` requests refused, 40 MB PUT in 1.1 s, object stored as
`aws:kms` with a version ID, and the Aurora row plus tutor email 4.1 s after upload.
Cloud Architecture Lab: HTTP 202 in 8 steps, with the SQS event source mapping invoking the workers in both
AZs ([image](../evidence/cloud-architecture-lab/03-walkthrough2-upload-simulation.png)).

## Failure: loss of one AZ

| Run | What failed | Result |
|---|---|---|
| Floci (`simulate.sh az-failure`) | Writer `exam-aurora-b` in ap-southeast-1b forced to fail over; API Lambda restricted to the surviving subnet | Failover in 5.9 s. Before: 216/216 autosaves OK, p50 44 ms. After: 1,169/1,169 OK, p50 46 ms, p95 92 ms. One stall of up to 22 s while Lambda recycled its ENIs. 19 of 19 attempts kept their answers. |
| Cloud Architecture Lab (AZ-A outage) | 4 resources in AZ-A | Autosave still returned HTTP 200 through API Lambda (AZ-B), and the simulator ran a Multi-AZ Aurora failover. 8 dependents survived through redundancy, with 0 cascading failures ([image](../evidence/cloud-architecture-lab/05-az-a-outage-failure-lab-impact.png)). |

The first lab run flagged the notify queue as a cascade: it was wired only to the AZ-A workers. That was
a gap in the diagram, not the stack, since one event source mapping serves both AZs. It was fixed by
drawing the edge to the AZ-B workers too, and the re-run showed no cascades.

The Analyze scorecard ([image](../evidence/cloud-architecture-lab/06-analyze-scorecard.png)) rates the design
**Resilient**:

| Category | Score |
|---|---|
| Availability | 100 % |
| Resilience | 95 % |
| Fault tolerance | 100 % |
| Scalability | 100 % |
| Security and isolation | 85 % |

It found no single points of failure, bottlenecks, security issues or configuration errors. It listed 12
*design* risks, all of them "dependency concentration" or "blast radius" notes on shared services: the
Aurora writer, DynamoDB, the gateway endpoints, the DLQs and the worker functions. Those risks are
accepted, and Assignment 3 revisits them.
</content>
</invoke>
