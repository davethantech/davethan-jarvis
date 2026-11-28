#!/usr/bin/env bash
set -euo pipefail

[[ ${JARVIS_STAGING_CONFIRM:-} == isolated && $EUID -eq 0 && $# -eq 3 ]]
checkout=$(realpath -e "$1")
revision=$2
hostname=$3
[[ $revision =~ ^[0-9a-f]{40}$ ]]
[[ $hostname =~ ^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])$ && $hostname == *.* ]]
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]]

if [[ ${JARVIS_STAGING_SKIP_PACKAGES:-} != 1 ]]; then
    apt-get update
    apt-get install -y ca-certificates curl git iproute2 nginx openssl python3.12-venv \
        postgresql-client-16 bubblewrap poppler-utils tesseract-ocr tesseract-ocr-eng
fi
id jarvis-staging >/dev/null 2>&1 || useradd --system --user-group --no-create-home jarvis-staging
install -d -m 0700 /etc/jarvis-staging
test -s /etc/jarvis-staging/tls/fullchain.pem
test -s /etc/jarvis-staging/tls/privkey.pem
test -s /etc/jarvis-staging/credentials/JARVIS_DATABASE_URL.cred
if [[ ! -f /etc/jarvis-staging/app.env ]]; then
    install -m 0600 "$checkout/deploy/staging-env.example" /etc/jarvis-staging/app.env
    sed -i "s/jarvis-staging\.davethan\.tech/$hostname/g" /etc/jarvis-staging/app.env
fi
grep -Fx "JARVIS_ALLOWED_HOSTS=$hostname,127.0.0.1" /etc/jarvis-staging/app.env >/dev/null

site=/etc/nginx/conf.d/jarvis-staging.conf
if [[ ! -f $site ]]; then
    install -m 0644 "$checkout/deploy/nginx-staging.conf.example" "$site"
    sed -i "s/jarvis-staging\.davethan\.tech/$hostname/g" "$site"
fi
grep -Fx "    server_name $hostname;" "$site" >/dev/null
nginx -t
bash "$checkout/deploy/staging-release.sh" install "$checkout" "$revision"
systemctl enable jarvis-staging.service
systemctl restart nginx
