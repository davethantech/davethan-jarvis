# Staging security assessment

| Boundary | Current acceptance evidence | Residual risk |
|---|---|---|
| Tenant separation | Independent processes, PostgreSQL roles and databases, host allowlist and secure host-only session cookies. Disposable tests try a cross-database connection, copied session and alternate host | Operators must provision independent secrets, routing and n8n instances. No shared-process isolation |
| Secret handling | Runtime service credentials override local environment fallback. File handling is tested | Exercise host encryption, recovery and coordinated rollover. Database and queue storage must be encrypted externally |
| Audit | Keyed chain validation across rotation, rollback detection and mock-tested compliance publishing for checkpoint heads and signed record segments | Verify independently managed Object Lock storage, schedule archival and preserve historical verifier keys |
| Agent queue | Limited user backlog, lease fencing and bounded retries. Only the existing local read tools can be invoked | An interrupted provider call can be charged again. Global spend controls and supervision are required |
| Approved actions | Local status transition and allowlisted optional relay notice with an independent reviewer, current-role revalidation and auditing | Relay disabled by default. Live acceptance requires a receiver that guarantees idempotency. Extend other actions separately |
| Knowledge ingestion | Restricted default visibility, bounded decoded input and whole-batch validation before writes. PDF/DOCX parsers have subprocess and Linux resource limits | OCR, other binary formats, filesystem sandboxing for parsers and archive processing require separate acceptance |
| Recovery and performance | Disposable database backup/restore and a mixed concurrency probe | Independent encrypted storage, VM acceptance, sustained load and measured recovery targets |

Treat the [staging checklist](STAGING.md#acceptance-gates) as a go-live gate. Nothing in this assessment authorizes access to production systems.
