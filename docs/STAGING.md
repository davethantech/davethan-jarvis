# Isolated Ubuntu staging provisioning

For the frozen release candidate, use the [final staging runbook](STAGING_RUNBOOK.md) and [live acceptance checklist](STAGING_ACCEPTANCE.md).

Use a dedicated Ubuntu 24.04 LTS host with the proposed 4 vCPU, 16 GB RAM and 160 GB NVMe. Choose non-production DNS and certificates. `jarvis-staging.davethan.tech` and `n8n-staging.davethan.tech` are configurable examples. Run commands from a trusted checkout. Replace the example values and use a password manager or workload identity for credentials.

## Provisioning and acceptance checklist

- [ ] Provision PostgreSQL 16 and pgvector on a dedicated service. As its staging database administrator, create a separate restricted role and database. For a local PostgreSQL staging instance, use:

  ```sh
  sudo -u postgres createuser --pwprompt jarvis_staging_app
  sudo -u postgres createdb --owner=jarvis_staging_app jarvis_staging_acme
  sudo -u postgres psql -d jarvis_staging_acme -v ON_ERROR_STOP=1 \
    -c 'REVOKE CONNECT ON DATABASE jarvis_staging_acme FROM PUBLIC' \
    -c 'CREATE EXTENSION vector'
  ```

- [ ] Install the staging TLS key and certificate at the paths in [the Jarvis site](../deploy/nginx-staging.conf.example) using your certificate tooling. Restrict ingress to test users and authorized event senders. Stage the database credential from standard input and bootstrap using a verified release SHA:

  ```sh
  sudo -v
  read -rsp 'Staging database DSN: ' STAGING_DSN; printf '\n'
  printf '%s' "$STAGING_DSN" | sudo env JARVIS_STAGING_CONFIRM=isolated \
    bash deploy/staging-credential.sh JARVIS_DATABASE_URL \
    jarvis-staging.service jarvis-staging-agent.service \
    jarvis-staging-delivery.service jarvis-staging-archive.service
  unset STAGING_DSN
  sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-bootstrap.sh \
    "$PWD" "$(git rev-parse HEAD)" jarvis-staging.davethan.tech
  sudo systemctl status jarvis-staging.service
  sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-preflight.sh
  ```

  The bootstrap installs Ubuntu packages, uses Python 3.12, configures the dedicated Nginx site and starts Jarvis. Keep a root-owned `0600` app environment file. The credential helper encrypts and verifies each value before switching the file, retains one prior encrypted copy and never restarts a service by itself. Restart only the named staging units after coordinated rotation. Roll back a credential by restoring its known-good encrypted file and verifying it with `systemd-creds decrypt` before restart. Use the [audit rotation procedure](AUDIT.md) for historical signing keys.

- [ ] Install the independent n8n instance. On the same isolated host with Docker Compose already installed, use:

  ```sh
  sudo install -m 0600 deploy/n8n-staging-env.example /etc/jarvis-staging/n8n.env
  sudoedit /etc/jarvis-staging/n8n.env
  sudo docker compose -p jarvis-staging-n8n -f deploy/n8n-staging-compose.yml config --quiet
  sudo docker compose -p jarvis-staging-n8n -f deploy/n8n-staging-compose.yml up -d
  sudo install -m 0644 deploy/nginx-n8n-staging.conf.example /etc/nginx/conf.d/jarvis-staging-n8n.conf
  sudo nginx -t
  sudo systemctl reload nginx
  ```

  Use a separate n8n encryption key, account, TLS files, database or data volume and workflow credentials. Replace the example host consistently in the env file and Nginx. Import and configure the 20 exports following [the workflow inventory](WORKFLOWS.md). With a separate n8n host, replace the workflow URL for Jarvis and verify the network boundary. Preserve the n8n volume and encryption key for recovery.

- [ ] Configure the optional agent, delivery and Object Lock workers with their isolated credential drop-ins. Set archive and backup health marker paths to a directory owned by the staging service identity. Verify Bubblewrap namespaces under that identity before enabling OCR. Then start only the configured workers:

  ```sh
  sudo -u jarvis-staging /usr/bin/bwrap --unshare-all --ro-bind /usr /usr \
    --ro-bind /lib /lib --ro-bind-try /lib64 /lib64 /usr/bin/true
  sudo systemctl enable --now jarvis-staging-agent.service
  sudo systemctl enable --now jarvis-staging-delivery.timer jarvis-staging-archive.timer
  sudo journalctl -u jarvis-staging-agent.service -u jarvis-staging-archive.service -n 40
  ```

  Configure `JARVIS_DOCUMENT_OCR_ENABLED=1` only after the preflight. Archive only to the approved independent Object Lock bucket. Set provider settings from [the provider guide](PROVIDER_TESTING.md), then review statuses and retries in **Operations health**. For each mapped feed, save its config under `/etc/jarvis-staging/sources/WFXX.json` and load its token and the n8n sender credential into the matching collector unit. Enable an instance with `sudo systemctl enable --now jarvis-staging-collector@WF02.timer` after validating its mapping. Use a systemd timer drop-in to adjust polling intervals where needed.

- [ ] Rehearse backup, restore and rollback. Define libpq services `jarvis_staging_acme` and `jarvis_staging_restore_acme` pointing to the intended source and a fresh isolated restore database. Run with the staging backup identity and its private directory:

  ```sh
  JARVIS_STAGING_CONFIRM=isolated PGSERVICE=jarvis_staging_acme \
    bash deploy/staging-db.sh backup /path/to/private/backup.dump
  time JARVIS_STAGING_CONFIRM=isolated PGSERVICE=jarvis_staging_restore_acme \
    bash deploy/staging-db.sh restore /path/to/private/backup.dump
  sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-release.sh rollback FULL_SHA
  ```

  Configure backup and recovery status paths for the restore operator and stage service. Verify restored audit signatures using the preserved keyring and confirm sample data before repointing staging. Match PostgreSQL major versions for dump and restore. Rollback of a release requires matching schema versions.

- [ ] Run acceptance with a dedicated administrator and synthetic fixtures. Load the nonsecret [acceptance template](../deploy/staging-acceptance-env.example), set the approved origins and configure the test login and event token through managed credentials. Confirm the agent profile and configured services before full mode:

  ```sh
  /opt/jarvis-staging/current/.venv/bin/python -m staging_acceptance
  /opt/jarvis-staging/current/.venv/bin/python -m staging_acceptance --full --provider github --provider mail
  ```

  Run from the active release directory or install the application modules in the acceptance environment. Omit unused provider options. Full mode submits one synthetic event and one read-only agent job, verifies audit continuity and checks fresh archive, backup and recovery markers. Independently exercise the enabled external delivery destinations and test accounts, physical microphone, host firewall, TLS renewal, backup retention and recovery/latency targets.

CI exercises the native Jarvis bootstrap, encrypted credential replacement, HTTPS and versioned rollback on disposable Ubuntu. It uses synthetic PostgreSQL restore, workflows and worker crashes. Real providers, real Object Lock and assigned-host acceptance require their isolated configuration.

For the optional assistant features and exact companion command, follow [personal assistant acceptance](PERSONAL_ASSISTANT.md). The staging runner has a `--personal` flag for its authenticated stream and manifest checks.
