# DAVETHAN JARVIS staging deployment runbook

Deploy the frozen application revision **f3b2dc7a13c7a2c3d0aaf0c72eaf2895962b3d9e**. PR #1 stays draft and unmerged. Scope is staging readiness, security review, defects and acceptance. Any application fix requires a recorded replacement SHA and regression testing. Production access and deployment require separate explicit approval.

Run the following in Bash on the dedicated staging host after the staging change is authorized. The example hostnames are configurable. Keep secrets, network addresses and evidence in the private change record.

## 1. Host, DNS and TLS

- Provision an encrypted Ubuntu 24.04 LTS host with systemd, 4 vCPU, 16 GB RAM and 160 GB NVMe as initial sizing. Provide independent encrypted backup storage, an operator identity with sudo, synchronized time, and patch and certificate renewal owners.
- Create A records for both names pointing to the assigned staging ingress, with a short initial TTL such as 300 seconds. Use private or split DNS for VPN-only access. Publish AAAA records only after verifying both IPv6 vhosts and firewall rules. Verify resolution from the tester network.
- Restrict SSH to administrators and TCP 443 to authorized testers and staging senders. Keep 8421, 5678 and 5432 on loopback. Obtain trusted certificates with the two names in the appropriate SANs. For private TLS, distribute the approved CA to staging clients, Windows devices, phones and integration runtimes. Use DNS validation or an approved private CA when access is private.

~~~bash
set -euo pipefail
RC=f3b2dc7a13c7a2c3d0aaf0c72eaf2895962b3d9e
JARVIS_HOST=jarvis-staging.davethan.tech
N8N_HOST=n8n-staging.davethan.tech
sudo apt-get update
sudo apt-get install -y git curl dnsutils ca-certificates nginx openssl \
  postgresql-16 postgresql-16-pgvector docker.io docker-compose-v2
sudo systemctl enable --now postgresql docker
sudo docker compose version
git clone --branch feature/enterprise-persistence-rag --single-branch \
  https://github.com/davethantech/davethan-jarvis.git davethan-jarvis-staging
cd davethan-jarvis-staging
git checkout --detach "$RC"
test "$(git rev-parse HEAD)" = "$RC"
test -z "$(git status --porcelain)"
dig +short A "$JARVIS_HOST"
dig +short A "$N8N_HOST"
sudo install -d -m 0700 /etc/jarvis-staging/{tls,n8n-tls}
~~~

If a package is unavailable, check the approved Noble repositories and Universe sources. Supply four absolute paths from your certificate issuer before running the next block. Use the firewall or network console to apply and test access rules. [Ubuntu pgvector package](https://packages.ubuntu.com/noble/postgresql-16-pgvector)

~~~bash
sudo install -m 0644 "$JARVIS_CERT_FILE" /etc/jarvis-staging/tls/fullchain.pem
sudo install -m 0600 "$JARVIS_KEY_FILE" /etc/jarvis-staging/tls/privkey.pem
sudo install -m 0644 "$N8N_CERT_FILE" /etc/jarvis-staging/n8n-tls/fullchain.pem
sudo install -m 0600 "$N8N_KEY_FILE" /etc/jarvis-staging/n8n-tls/privkey.pem
sudo openssl x509 -in /etc/jarvis-staging/tls/fullchain.pem -noout -checkhost "$JARVIS_HOST"
sudo openssl x509 -in /etc/jarvis-staging/n8n-tls/fullchain.pem -noout -checkhost "$N8N_HOST"
~~~

## 2. PostgreSQL 16

Run once on a fresh staging cluster. Confirm loopback binding, SCRAM password authentication, and no grants to other application databases. For a separate approved database host, use a private route and sslmode=verify-full with its trusted CA.

~~~bash
sudo -u postgres psql -X -Atc 'SHOW server_version; SHOW listen_addresses; SHOW password_encryption;'
sudo -u postgres psql -X -c 'SELECT line_number,type,database,user_name,address,auth_method,error FROM pg_hba_file_rules;'
sudo -u postgres createuser --pwprompt --no-superuser --no-createdb --no-createrole jarvis_staging_app
sudo -u postgres createdb --owner=jarvis_staging_app jarvis_staging_pilot
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d jarvis_staging_pilot \
  -c 'REVOKE CONNECT ON DATABASE jarvis_staging_pilot FROM PUBLIC' \
  -c 'REVOKE CREATE ON SCHEMA public FROM PUBLIC' -c 'CREATE EXTENSION vector'
psql -X -h 127.0.0.1 -U jarvis_staging_app -d jarvis_staging_pilot \
  -W -c "SELECT current_user, current_database(), '[1,2]'::vector;"
~~~

## 3. Credentials and native release

Use isolated vault values. Provide a libpq DSN using host=127.0.0.1, port=5432, dbname=jarvis_staging_pilot, user=jarvis_staging_app and the database password, with libpq quoting as needed. Use separate high-entropy workflow tokens and an audit key of at least 32 characters. The helper stages host-bound encrypted credentials. Preserve the vault originals for disaster recovery. Configure signing before the first audit entry.

~~~bash
set +x
sudo -v
credential() (
  local name=$1 value
  shift
  IFS= read -rsp "Value for $name: " value
  printf '\n' >&2
  test -n "$value"
  printf '%s' "$value" | sudo env JARVIS_STAGING_CONFIRM=isolated \
    bash deploy/staging-credential.sh "$name" "$@"
)
app=jarvis-staging.service
agent=jarvis-staging-agent.service
delivery=jarvis-staging-delivery.service
archive=jarvis-staging-archive.service
credential JARVIS_DATABASE_URL "$app" "$agent" "$delivery" "$archive"
credential JARVIS_AUDIT_HMAC_KEY "$app" "$agent" "$delivery" "$archive"
credential JARVIS_REPORT_WORKER_TOKEN "$app"
credential JARVIS_OBSERVATION_WORKER_TOKEN "$app"
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-bootstrap.sh "$PWD" "$RC" "$JARVIS_HOST"
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-preflight.sh
test "$(sudo readlink -f /opt/jarvis-staging/current)" = "/opt/jarvis-staging/releases/$RC"
curl --fail --silent --show-error "https://$JARVIS_HOST/api/health"
sudo -u postgres psql -X -d jarvis_staging_pilot -Atc 'SELECT max(version) FROM schema_migrations'
~~~

Expect migration 14. Use curl --cacert with the approved CA when needed. Create dedicated accounts with distinct vault passwords of at least 14 characters. Use a dedicated Workspace test identity for SSO.

~~~bash
for role in admin leadership employee; do
  sudo systemd-run --wait --collect --pty --uid=jarvis-staging --gid=jarvis-staging \
    --working-directory=/opt/jarvis-staging/current \
    --property='EnvironmentFile=/etc/jarvis-staging/app.env' \
    --property='LoadCredentialEncrypted=JARVIS_DATABASE_URL:/etc/jarvis-staging/credentials/JARVIS_DATABASE_URL.cred' \
    --property='LoadCredentialEncrypted=JARVIS_AUDIT_HMAC_KEY:/etc/jarvis-staging/credentials/JARVIS_AUDIT_HMAC_KEY.cred' \
    /opt/jarvis-staging/current/.venv/bin/python -m app \
    "$role@pilot.example.invalid" --role "$role"
done
~~~

For rotation, stage the replacement, restart the affected staging units, test their access, then revoke the old provider credential. The helper preserves one prior encrypted copy. Preserve historical audit verification keys separately. [Audit procedures](AUDIT.md)

## 4. Independent n8n

The supplied Compose file runs n8n on loopback port 5678 with a dedicated persistent SQLite volume. Jarvis uses PostgreSQL separately. Use these commands on a fresh instance. Keep the generated n8n encryption key in the vault for recovery and verify the pinned image against the security policy before starting.

~~~bash
sudo test ! -e /etc/jarvis-staging/n8n.env
sudo install -m 0600 deploy/n8n-staging-env.example /etc/jarvis-staging/n8n.env
sudo sed -i "s/n8n-staging\.davethan\.tech/$N8N_HOST/g" /etc/jarvis-staging/n8n.env
(
  set +x
  IFS= read -rsp 'Vault-generated n8n encryption key: ' key
  printf '\n' >&2
  [[ $key =~ ^[A-Za-z0-9_-]{32,}$ ]]
  printf 'N8N_ENCRYPTION_KEY=%s\nGENERIC_TIMEZONE=UTC\nTZ=UTC\n' "$key" |
    sudo tee -a /etc/jarvis-staging/n8n.env >/dev/null
)
n8n() { sudo docker compose -p jarvis-staging-n8n -f "$PWD/deploy/n8n-staging-compose.yml" "$@"; }
n8n config --quiet
n8n pull
n8n up -d
sudo install -m 0644 deploy/nginx-n8n-staging.conf.example /etc/nginx/conf.d/jarvis-staging-n8n.conf
sudo sed -i "s/n8n-staging\.davethan\.tech/$N8N_HOST/g" /etc/nginx/conf.d/jarvis-staging-n8n.conf
sudo nginx -t
sudo systemctl reload nginx
curl --fail --silent --show-error "https://$N8N_HOST/healthz/readiness"
sudo ss -ltn '( sport = :8421 or sport = :5678 or sport = :5432 )'
~~~

Create the dedicated n8n owner in the HTTPS editor. Restrict editor access to administrators and webhook access to approved senders. The bundled proxy applies one ingress policy to the whole vhost. Configure and verify path-specific ingress if senders and editors have different access rules.

Create Header Auth credentials named **Jarvis report worker**, **Jarvis observation worker**, and **Jarvis event sender**. Each uses the Authorization header with a Bearer value. Match the first two values to the staged app credentials. Use a separate vault token for senders. Import once. The frozen exports target the disposable CI port 8000. Rewrite the URLs only in temporary import copies so n8n uses the native staging port 8421 and the checked-out release remains clean.

~~~bash
(
  temp=$(mktemp -d)
  trap 'rm -f -- "$temp"/*.json; rmdir -- "$temp"' EXIT
  for file in workflows/*.json; do
    sed 's@http://127\.0\.0\.1:8000/@http://127.0.0.1:8421/@g' "$file" > "$temp/${file##*/}"
  done
  test "$(find "$temp" -name '*.json' -type f | wc -l)" -eq 21
  if grep -Fq '127.0.0.1:8000' "$temp"/*.json; then
    echo 'An import still uses the CI port' >&2
    exit 1
  fi
  import_dir=$(n8n exec -T n8n mktemp -d)
  tar -C "$temp" -cf - . | n8n exec -T n8n tar -C "$import_dir" -xf -
  n8n exec -T n8n n8n import:workflow --separate --input="$import_dir"
)
~~~

In the editor, bind Generate report, observation delivery, and event webhook nodes to their corresponding credentials. Verify the three node types reach the expected loopback endpoints. Run the health workflow manually, then publish the 20 business workflows. Verify normal UTC schedules for WF01 and WF15. Keep a consistent n8n volume snapshot and restore it with its original encryption key in a separate instance. [Workflow inventory and setup](WORKFLOWS.md) · [n8n CLI](https://docs.n8n.io/deploy/host-n8n/configure-n8n/use-the-command-line/)

## 5. Integrations and workers

Use sudoedit /etc/jarvis-staging/app.env for nonsecret settings. Preserve root ownership and mode 0600. Keep feature flags off until dependencies are approved and tested. Use the credential function for secrets.

| Capability | Configuration |
|---|---|
| Hosted voice | Stage OPENAI_API_KEY for the app. Set JARVIS_HOSTED_VOICE_ENABLED=1 and JARVIS_VOICE_ENTERPRISE_ENABLED=1 after approving data handling. Set JARVIS_VOICE_SECONDS, JARVIS_VOICE_RESERVE_MICROS, JARVIS_VOICE_DAILY_MICROS and the dedicated provider project's billing controls. |
| Agents and vector retrieval | Stage OPENAI_API_KEY for the required app and agent units. Set OPENAI_MODEL, OPENAI_EMBEDDING_MODEL and positive call and spending limits. Enable JARVIS_AI_ENABLED and JARVIS_AGENT_MODEL_ENABLED for agent tests. Enable JARVIS_EMBEDDINGS_ENABLED and JARVIS_VECTOR_ENABLED with the approved model and reindex the synthetic corpus. Approve external RAG separately. |
| SSO | Configure an isolated Workspace client with GOOGLE_CLIENT_ID, GOOGLE_ALLOWED_DOMAIN and GOOGLE_REDIRECT_URI set to the exact staging HTTPS /api/auth/google/callback. Stage GOOGLE_CLIENT_SECRET for the app and enable JARVIS_GOOGLE_ENABLED. |
| Mail, GitHub and n8n | Use the repository's environment reference and dedicated read-only staging resources. Test each selected provider before enabling scheduled access. |
| Collectors and relay | Configure JARVIS_COLLECTOR_N8N_URL and JARVIS_COLLECTOR_N8N_HOST and stage JARVIS_COLLECTOR_N8N_TOKEN on the sender units. Use unique source credential names. Set the approved relay origin and token and verify its idempotency contract before enabling workflow delivery. |
| Audit archive | Install AWS CLI through the approved package channel and verify the archive unit's scoped staging identity. Configure independent bucket, owner, prefix, retention and health paths. Verify compliance retention on an uploaded version. |
| OCR and Windows | Verify Bubblewrap under the service identity. Enable JARVIS_DOCUMENT_OCR_ENABLED for approved files and JARVIS_SCREEN_OCR_ENABLED for one-frame screen acceptance. Enable JARVIS_DESKTOP_ENABLED for authorized test devices. |

~~~bash
# Stage only credentials consumed by enabled integrations.
credential OPENAI_API_KEY "$app" "$agent"
credential GOOGLE_CLIENT_SECRET "$app"
credential N8N_API_KEY "$app"
credential JARVIS_GITHUB_ACTIVITY_TOKEN "$app"
credential MAIL_USERNAME "$app"
credential MAIL_PASSWORD "$app"
credential JARVIS_NOTIFICATION_RELAY_TOKEN "$app" "$delivery"
sudo -u jarvis-staging /usr/bin/bwrap --unshare-all --ro-bind /usr /usr \
  --ro-bind /lib /lib --ro-bind-try /lib64 /lib64 /usr/bin/true
sudo systemctl restart jarvis-staging.service
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-preflight.sh
# Run each line only after verifying the corresponding dependency.
sudo systemctl enable --now jarvis-staging-agent.service
sudo systemctl enable --now jarvis-staging-delivery.timer
sudo systemctl enable --now jarvis-staging-archive.timer
sudo journalctl -u jarvis-staging.service -u jarvis-staging-agent.service -n 50 --no-pager
~~~

Install each of the 13 mapped source files as one reviewed JSON object. This example expects WF02_REVIEWED_JSON to point to the operator's staging-only mapping. Schedule the five built-in collectors through isolated operator automation with the documented source arguments. [Provider verification](PROVIDER_TESTING.md) · [Collector contracts](WORKFLOWS.md)

~~~bash
sudo install -d -m 0700 /etc/jarvis-staging/sources
sudo install -m 0600 "$WF02_REVIEWED_JSON" /etc/jarvis-staging/sources/WF02.json
credential JARVIS_SOURCE_WF02_TOKEN jarvis-staging-collector@WF02.service
credential JARVIS_COLLECTOR_N8N_TOKEN jarvis-staging-collector@WF02.service
sudo systemctl start jarvis-staging-collector@WF02.service
sudo systemctl enable --now jarvis-staging-collector@WF02.timer
~~~

## 6. Windows and mobile

On an approved Windows test device, use a standard account, trusted staging HTTPS, Git, Python 3.12 and Windows PowerShell under organizational signing policy. Run from the verified checkout.

~~~powershell
$Release = 'f3b2dc7a13c7a2c3d0aaf0c72eaf2895962b3d9e'
$StagingHost = 'jarvis-staging.davethan.tech'
git checkout --detach $Release
if ((git rev-parse HEAD) -ne $Release) { throw 'Unexpected release' }
py -3.12 -m venv .venv
$Python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $Python -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'Failed to install companion dependencies' }
.\deploy\install-windows-companion.ps1 -Origin "https://$StagingHost" -ApprovedHost $StagingHost -Python $Python -ValidateOnly
.\deploy\install-windows-companion.ps1 -Origin "https://$StagingHost" -ApprovedHost $StagingHost -Python $Python
~~~

Run the printed tray script from Windows PowerShell. Retain the reviewed Python environment. Sign in through **Review pending desktop actions** when prompted. The local listener starts off. Enable it from the tray, and select Quit to stop it. Apply organizational signing before wider distribution.

On Android Chrome, open the HTTPS origin, sign in, open the menu and choose **Install app** or **Add to Home screen**. On iOS Safari, open the origin, use **Share → Add to Home Screen**, and switch on **Open as Web App** if offered. Launch from the icon, complete Assistant setup, and grant device permissions when testing the relevant function. Record OS and browser versions. [Chrome web apps](https://support.google.com/chrome/answer/9658361) · [Apple web apps](https://support.apple.com/guide/iphone/bookmark-a-website-iph42ab2f3a7/ios)

## 7. Execute and record acceptance

Use the approved HTTPS origins and dedicated synthetic data. The enterprise voice flag below checks readiness and the authenticated local stream. The full gate submits a synthetic workflow event and queues a test agent job. Supply JARVIS_ACCEPTANCE_CA_FILE for the approved private CA. Run --personal for personal-only staging and append --provider github or --provider mail to the full gate only when configured.

~~~bash
cd /opt/jarvis-staging/current
export JARVIS_STAGING_CONFIRM=isolated
export JARVIS_ACCEPTANCE_HOST="$JARVIS_HOST" JARVIS_ACCEPTANCE_URL="https://$JARVIS_HOST"
export JARVIS_ACCEPTANCE_N8N_HOST="$N8N_HOST" JARVIS_ACCEPTANCE_N8N_URL="https://$N8N_HOST"
.venv/bin/python -m staging_acceptance
(
  set +x
  IFS= read -rp 'Acceptance email: ' JARVIS_ACCEPTANCE_EMAIL
  IFS= read -rsp 'Acceptance password: ' JARVIS_ACCEPTANCE_PASSWORD
  printf '\n'
  export JARVIS_ACCEPTANCE_EMAIL JARVIS_ACCEPTANCE_PASSWORD
  .venv/bin/python -m staging_acceptance --enterprise-voice
  IFS= read -rp 'Synthetic agent profile ID: ' JARVIS_ACCEPTANCE_AGENT_PROFILE
  IFS= read -rsp 'Staging event sender token: ' JARVIS_COLLECTOR_N8N_TOKEN
  printf '\n'
  export JARVIS_ACCEPTANCE_AGENT_PROFILE JARVIS_COLLECTOR_N8N_TOKEN
  .venv/bin/python -m staging_acceptance --full
)
~~~

Record results in the [live acceptance matrix](STAGING_ACCEPTANCE.md).

## 8. Recovery and change approval

Before upgrading, record the active SHA and schema. Quiesce writers in an approved staging window. Capture the database, consistent n8n snapshot, encrypted configuration, vault originals, and audit verifier keys. Configure the two libpq profiles in a private service file using the dedicated backup and restore identities. Restore into a fresh empty jarvis_staging_restore_* database. Its restore operator must be allowed to install pgvector during restore.

~~~bash
cd /opt/jarvis-staging/current
umask 077
DUMP="$APPROVED_BACKUP_DIR/jarvis-staging-$(date -u +%Y%m%dT%H%M%SZ).dump"
JARVIS_STAGING_CONFIRM=isolated PGSERVICE=jarvis_staging_pilot bash deploy/staging-db.sh backup "$DUMP"
time env JARVIS_STAGING_CONFIRM=isolated PGSERVICE=jarvis_staging_restore_pilot bash deploy/staging-db.sh restore "$DUMP"
# Only after confirming equal migration sets and an authorized rollback target.
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-release.sh rollback "$PREVIOUS_RELEASE_SHA"
~~~

Across different migration sets, pair the previous application with its compatible backup. Verify audit continuity, n8n credential decryption, representative records, role checks, worker recovery and HTTPS before switching staging traffic. Measure recovery time and data loss against approved targets.

For defects record the acceptance item, SHA, role, timestamp, expected and actual behavior, and redacted run references. Stop acceptance for unintended disclosure, unauthorized actions, or unverified recovery. Disable the affected staging capability under the change process. Reproduce in disposable infrastructure and track fixes on the same draft PR. Record operations, security and service-owner sign-off and any accepted deferrals. A passing staging run does not grant production approval.
