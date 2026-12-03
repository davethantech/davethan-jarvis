# Production enablement gates

The JARVIS release is deployed, but deployment alone does not authorize production actions. This file defines the fail-closed transition from the previous pilot configuration to the supported production action scope.

## What this release can execute

The current code supports a narrow governed n8n workflow lifecycle: create or update an allowlisted workflow, publish/unpublish it, and trigger an approved POST webhook. A request is not an action. It requires a separate reviewer, then an authorised manager to execute. Workflow nodes are default-deny; external-service, shell, code, database and file nodes are not admitted by default.

The application does **not** support unrestricted AI, arbitrary shell commands, arbitrary code execution, or autonomous changes to company systems. These are not enabled by changing a mode flag.

## Required server configuration

Use the existing managed service credential mechanism for secrets. Do not paste credentials into a terminal transcript, commit them, or put them in Git.

Set the following non-secret EnvironmentFile values only after completing each corresponding acceptance task:

```ini
JARVIS_DEPLOYMENT_MODE=production
JARVIS_SECURE_COOKIE=1
JARVIS_ALLOWED_HOSTS=jarvis.davethan.tech
JARVIS_REQUIRE_POSTGRES=1
JARVIS_LOCAL_LOGIN_ENABLED=0
JARVIS_SSO_MFA_ENFORCED=1
JARVIS_TOOL_CALLING_ENABLED=1
JARVIS_N8N_ENABLED=1
JARVIS_N8N_INSTANCE_REVIEWED=1
JARVIS_N8N_NODE_POLICY_REVIEWED=1
JARVIS_N8N_WRITE_SCOPES_VERIFIED=1
JARVIS_PRODUCTION_HOST_REVIEWED=1
JARVIS_PRODUCTION_BACKUP_RESTORE_VERIFIED=1
JARVIS_PRODUCTION_MONITORING_CONFIGURED=1
JARVIS_PRODUCTION_ACTION_POLICY_REVIEWED=1
```

Provision these credentials through the service credential store: `JARVIS_DATABASE_URL` (PostgreSQL DSN), `JARVIS_AUDIT_HMAC_KEY` (stable 32+ character ASCII key), `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` (HTTPS), `GOOGLE_ALLOWED_DOMAIN`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `JARVIS_N8N_URL`, and `N8N_API_KEY`.

The SSO and operational-review variables are attestations, not automatic checks of the external provider or host. Set them only after an administrator has independently confirmed MFA enforcement, recovery access, host security, off-host backup/restore, external monitoring, and the approved action/credential policy.

## Verification

An authenticated administrator can open **Production readiness** in the JARVIS dashboard or request `GET /api/operations/readiness`. The endpoint reports each non-secret gate and performs a live read-only n8n API check. External n8n workflow writes are locked until every gate passes. The execution endpoint repeats the checks immediately before making an external request.

The current SQLite database cannot be promoted by setting an environment variable. Provision PostgreSQL, migrate/restore the existing data with a reviewed procedure, verify audit integrity, and retain a recoverable backup before setting PostgreSQL as required. Keep the original SQLite database and deployment backup until the migration is accepted.

After enabling Google SSO, verify a separate administrator and reviewer can sign in through Workspace before disabling local password login. Do not disable the only working administrator login before validating recovery access.

## Current implementation boundary

A successful readiness check enables only the governed n8n workflow lifecycle. It does not imply that arbitrary n8n nodes, email sending, CRM/ERP writes, GitHub deployment, finance actions, or general agent autonomy are implemented. Each additional connector/action type requires an explicit schema, permission policy, destination and credential scope, approval behavior, idempotency/retry semantics, audit evidence and tests.
