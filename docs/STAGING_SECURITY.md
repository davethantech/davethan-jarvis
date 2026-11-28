# Staging security assessment

| Boundary | Current acceptance evidence | Residual risk |
|---|---|---|
| Tenant separation | Independent processes, PostgreSQL roles and databases, host allowlist and secure host-only session cookies. Disposable tests try a cross-database connection, copied session and alternate host | Operators must provision independent secrets, routing and n8n instances. No shared-process isolation |
| Secret handling | Runtime service credentials override environment variables. Disposable Ubuntu exercises encrypted replacement and service activation | Exercise coordinated provider key rollover and recovery. Protect database and queue storage with host encryption |
| Audit | Keyed chain rotation, rollback detection, scheduled publication, mocked compliance receipts and durable replay | Verify independently managed Object Lock storage and retain historical verifier keys |
| Agent queue | Limited backlog, lease fencing, bounded retries, call reservations and supervised jobs. Disposable tests kill a worker and drain its queue | An interrupted provider call can be charged again. Configure provider-enforced spend limits and test long-running workloads |
| Approved actions | Local status transition, optional relay notice and failed-delivery retry with independent review, current-role revalidation and auditing | Relay disabled by default. Verify actual receiver idempotency and require a separate policy review for additional action types |
| Knowledge ingestion | Private default, bounded input, resumable batches, OCR and subprocess resource limits. Staging requires a Bubblewrap namespace | Verify namespace support under the assigned service identity and document quality with representative files |
| Recovery and performance | Disposable database backup/restore and a mixed concurrency probe | Independent encrypted storage, VM acceptance, sustained load and measured recovery targets |

Treat the [staging checklist](STAGING.md#provisioning-and-acceptance-checklist) as a go-live gate. Nothing in this assessment authorizes access to production systems.
