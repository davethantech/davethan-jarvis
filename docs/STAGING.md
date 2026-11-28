# Native isolated staging

Use a dedicated Linux VM with systemd, Python 3.12 with venv, Nginx, PostgreSQL 16 client tools, and a dedicated PostgreSQL 16 server or service with pgvector. Match the dump and restore tools to the database major version. Use synthetic records and separate accounts for Jarvis and n8n. Do not reuse production domains, database roles, keys, ports, or destinations.

The proposed host profile is Ubuntu 24.04 LTS, 4 vCPU, 16 GB RAM and 160 GB NVMe. Use `jarvis-staging.davethan.tech` and `n8n-staging.davethan.tech` only as configurable DNS examples. Apply the selected Jarvis hostname consistently in the Nginx site and `JARVIS_ALLOWED_HOSTS`. Configure the independent n8n instance with [its environment template](../deploy/n8n-staging-env.example) and [separate TLS proxy](../deploy/nginx-n8n-staging.conf.example). Use distinct service identities, credential stores and test datasets.

## Provision and install

1. Create the unprivileged system user and group `jarvis-staging`. Create `/etc/jarvis-staging/app.env` from [the environment template](../deploy/staging-env.example) with root ownership and mode 0600. Replace the example hostname and retain the loopback entry for health checks.
2. Create a dedicated database named `jarvis_staging_<name>` and a staging database role. Provision pgvector with a database administrator. Restrict CONNECT and ownership to the intended role and management accounts. Use separate application instances, hostnames, and database credentials for different tenants. A single process serves one database. Shared-process multitenancy is outside this deployment design.
3. For secrets, add a systemd drop-in under `/etc/systemd/system/jarvis-staging.service.d/` with a `[Service]` section and one `LoadCredentialEncrypted=NAME:/etc/jarvis-staging/credentials/NAME.cred` per managed value. Supported names include `JARVIS_DATABASE_URL`, `JARVIS_AUDIT_HMAC_KEY`, the report and observation worker tokens, `OPENAI_API_KEY`, and credentials named in the integration guide. The runtime file wins over an environment fallback. Provision encrypted files with the host's systemd credential tooling. Keep recovery material outside the host.
4. From a trusted checkout use `sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-release.sh install CHECKOUT FULL_SHA`. Set `JARVIS_STAGING_PYTHON` to an absolute trusted Python 3.12 path when it is outside `/usr/bin`. The script builds a versioned release, sets the active symlink, restarts only the staging unit and checks the loopback health endpoint. Review the journal if activation fails.
5. Configure the separate HTTPS hostname and certificate in [the Nginx template](../deploy/nginx-staging.conf.example). Run `nginx -t` before enabling the staging site. Restrict ingress to test users and approved source networks. Configure a separate n8n instance and credential store following [the workflow inventory](WORKFLOWS.md).

Secret replacement uses a staged encrypted file and a service restart. Apply managed credential drop-ins separately to each worker that needs them. Enable `jarvis-staging-agent.service` and `jarvis-staging-delivery.timer` only after verifying their isolated configuration. For worker and provider secrets coordinate replacement with clients. Rotate audit signing keys with the [verified audit procedure](AUDIT.md).

## Backup and rollback

Use separate libpq services for the intended staging database and an empty database named `jarvis_staging_restore_<name>`. Pass `JARVIS_STAGING_CONFIRM=isolated` and the selected `PGSERVICE` when using `bash deploy/staging-db.sh backup FILE` or `restore FILE`. Use a private backup directory. Encrypt and copy backups to independently retained storage. Verify restoration before testing a schema upgrade. The CI drill restores the dataset into a new database and checks a synthetic record and pgvector.

Use `staging-release.sh rollback FULL_SHA` for releases with matching migration versions. For an incompatible schema, restore into an empty database, verify recovery, and repoint the isolated application deliberately. The script never rolls back a database automatically.

Monitor HTTPS and loopback health, failed systemd restarts, application errors in the journal, n8n failures, PostgreSQL capacity and backup age. Restore and test audit key availability as part of a recovery drill.

## Acceptance gates

- [ ] Verify native installation, Nginx TLS and systemd startup on a disposable Linux VM.
- [ ] Verify database role grants, separate tenant credentials, HTTPS hostname boundaries, and per-instance n8n credentials.
- [ ] Restore a representative encrypted backup and record recovery time and loss window.
- [ ] Test provider endpoints, live browser microphone and notification destinations with dedicated staging credentials.
- [ ] Run capacity, concurrency and failure drills with representative synthetic data.
- [ ] Verify immutable retention, external audit anchoring, durable agent recovery and approved-action execution before enabling those capabilities.
