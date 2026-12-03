#!/usr/bin/env bash
set -euo pipefail

sudo install -d -m 0700 /etc/jarvis-staging /etc/jarvis-staging/tls
stage_credential() {
    printf 'postgresql://jarvis_test:%s@127.0.0.1:5432/jarvis_staging_native%s' "$PGPASSWORD" "$1" |
      sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-credential.sh JARVIS_DATABASE_URL jarvis-staging.service
}
stage_credential ''

sudo openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=jarvis-staging.example.invalid \
    -addext subjectAltName=DNS:jarvis-staging.example.invalid -keyout /etc/jarvis-staging/tls/privkey.pem \
    -out /etc/jarvis-staging/tls/fullchain.pem >/dev/null 2>&1
sudo install -m 0644 /etc/jarvis-staging/tls/fullchain.pem "$RUNNER_TEMP/jarvis-staging-ca.pem"
previous=$(git rev-parse HEAD)
python_path=$(command -v python)
sudo env JARVIS_STAGING_CONFIRM=isolated JARVIS_STAGING_PYTHON="$python_path" JARVIS_STAGING_SKIP_PACKAGES=1 \
    bash deploy/staging-bootstrap.sh "$PWD" "$previous" jarvis-staging.example.invalid
stage_credential '?application_name=fixture-rotated'
sudo test -s /etc/jarvis-staging/credentials/JARVIS_DATABASE_URL.previous.cred
sudo systemd-creds decrypt --name=JARVIS_DATABASE_URL /etc/jarvis-staging/credentials/JARVIS_DATABASE_URL.cred - |
    python -c 'import sys; assert sys.stdin.read().endswith("?application_name=fixture-rotated")'
tree=$(git rev-parse HEAD^{tree})
next=$(printf 'Synthetic staging release\n' | git -c user.name='CI fixture' \
    -c user.email='fixture@test.invalid' commit-tree "$tree" -p "$previous")
sudo env JARVIS_STAGING_CONFIRM=isolated JARVIS_STAGING_PYTHON="$python_path" \
    bash deploy/staging-release.sh install "$PWD" "$next"
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-release.sh rollback "$previous"
[[ $(readlink /opt/jarvis-staging/current) == "/opt/jarvis-staging/releases/$previous" ]]
sudo systemd-analyze verify /etc/systemd/system/jarvis-staging-agent.service \
    /etc/systemd/system/jarvis-staging-delivery.service /etc/systemd/system/jarvis-staging-delivery.timer \
    /etc/systemd/system/jarvis-staging-archive.service /etc/systemd/system/jarvis-staging-archive.timer
sudo systemctl start jarvis-staging-delivery.service
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-preflight.sh
sudo install -m 0600 deploy/n8n-staging-env.example /etc/jarvis-staging/n8n.env
sudo docker compose -p jarvis-staging-n8n -f deploy/n8n-staging-compose.yml config --quiet

curl --fail --silent --show-error --noproxy '*' \
    --resolve jarvis-staging.example.invalid:443:127.0.0.1 \
    --cacert "$RUNNER_TEMP/jarvis-staging-ca.pem" \
    https://jarvis-staging.example.invalid/api/health | python -c 'import json, sys; assert json.load(sys.stdin)["status"] == "ok"'
