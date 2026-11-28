#!/usr/bin/env bash
set -euo pipefail

sudo useradd --system --user-group --no-create-home jarvis-staging
sudo install -d -m 0700 /etc/jarvis-staging /etc/jarvis-staging/tls
sudo install -d -m 0755 /etc/systemd/system/jarvis-staging.service.d
sudo install -m 0600 deploy/staging-env.example /etc/jarvis-staging/app.env
sudo sed -i 's/jarvis-staging\.davethan\.tech/jarvis-staging.example.invalid/g' /etc/jarvis-staging/app.env
printf 'postgresql://jarvis_test:%s@127.0.0.1:5432/jarvis_staging_native' "$PGPASSWORD" |
    sudo systemd-creds encrypt --with-key=host --name=JARVIS_DATABASE_URL - /etc/jarvis-staging/database.cred
printf '[Service]\nLoadCredentialEncrypted=JARVIS_DATABASE_URL:/etc/jarvis-staging/database.cred\n' |
    sudo tee /etc/systemd/system/jarvis-staging.service.d/database.conf >/dev/null

sudo openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=jarvis-staging.example.invalid \
    -addext subjectAltName=DNS:jarvis-staging.example.invalid -keyout /etc/jarvis-staging/tls/privkey.pem \
    -out /etc/jarvis-staging/tls/fullchain.pem >/dev/null 2>&1
sudo install -m 0644 /etc/jarvis-staging/tls/fullchain.pem "$RUNNER_TEMP/jarvis-staging-ca.pem"
sudo install -m 0644 deploy/nginx-staging.conf.example /etc/nginx/conf.d/jarvis-staging.conf
sudo sed -i 's/jarvis-staging\.davethan\.tech/jarvis-staging.example.invalid/g' /etc/nginx/conf.d/jarvis-staging.conf
sudo nginx -t
sudo systemctl restart nginx

previous=$(git rev-parse HEAD)
python_path=$(command -v python)
sudo env JARVIS_STAGING_CONFIRM=isolated JARVIS_STAGING_PYTHON="$python_path" \
    bash deploy/staging-release.sh install "$PWD" "$previous"
tree=$(git rev-parse HEAD^{tree})
next=$(printf 'Synthetic staging release\n' | git -c user.name='CI fixture' \
    -c user.email='fixture@test.invalid' commit-tree "$tree" -p "$previous")
sudo env JARVIS_STAGING_CONFIRM=isolated JARVIS_STAGING_PYTHON="$python_path" \
    bash deploy/staging-release.sh install "$PWD" "$next"
sudo env JARVIS_STAGING_CONFIRM=isolated bash deploy/staging-release.sh rollback "$previous"
[[ $(readlink /opt/jarvis-staging/current) == "/opt/jarvis-staging/releases/$previous" ]]
sudo systemd-analyze verify /etc/systemd/system/jarvis-staging-agent.service \
    /etc/systemd/system/jarvis-staging-delivery.service /etc/systemd/system/jarvis-staging-delivery.timer
sudo systemctl start jarvis-staging-delivery.service

curl --fail --silent --show-error --noproxy '*' \
    --resolve jarvis-staging.example.invalid:443:127.0.0.1 \
    --cacert "$RUNNER_TEMP/jarvis-staging-ca.pem" \
    https://jarvis-staging.example.invalid/api/health | python -c 'import json, sys; assert json.load(sys.stdin)["status"] == "ok"'
