# Staging security assessment

| Boundary | Current acceptance evidence | Residual risk |
|---|---|---|
| Tenant separation | Independent processes, PostgreSQL roles and databases, host allowlist and secure host-only session cookies. Disposable tests try a cross-database connection, copied session and alternate host | Operators must provision independent secrets, routing and n8n instances. No shared-process isolation |
| Secret handling | Runtime service credentials override local environment fallback. File handling is tested | Exercise host encryption, recovery and coordinated rollover. Database and queue storage must be encrypted externally |
| Audit | Keyed chain validation and rollback detection against a separately kept checkpoint | Configure immutable off-host retention and key rotation. Preserve the relevant verifier keys with recovery material |
| Agent queue | Limited user backlog, lease fencing and bounded retries. Only the existing local read tools can be invoked | An interrupted provider call can be charged again. Global spend controls and supervision are required |
| Approved actions | Single supported status transition with separate requester and reviewer, current-role revalidation and an atomic audit record | No external write adapters are enabled. Each future action requires a separate permission and idempotency review |
| Knowledge ingestion | Restricted default visibility, bounded decoded input and whole-batch validation before writes | Binary documents and archive processing require separate parsing isolation and acceptance |
| Recovery and performance | Disposable database backup/restore and a mixed concurrency probe | Independent encrypted storage, VM acceptance, sustained load and measured recovery targets |

Treat the [staging checklist](STAGING.md#acceptance-gates) as a go-live gate. Nothing in this assessment authorizes access to production systems.
