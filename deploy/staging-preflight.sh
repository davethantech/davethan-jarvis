#!/usr/bin/env bash
set -euo pipefail

[[ ${JARVIS_STAGING_CONFIRM:-} == isolated && $EUID -eq 0 ]]
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 ]]
[[ $(stat -c '%u:%a' /etc/jarvis-staging/app.env) == 0:600 ]]
[[ $(stat -c '%u:%a' /etc/jarvis-staging/credentials) == 0:700 ]]
grep -Fx JARVIS_SECURE_COOKIE=1 /etc/jarvis-staging/app.env >/dev/null
grep -Fx JARVIS_REQUIRE_POSTGRES=1 /etc/jarvis-staging/app.env >/dev/null
grep -Fx JARVIS_REQUIRE_PARSER_SANDBOX=1 /etc/jarvis-staging/app.env >/dev/null
systemctl is-active --quiet jarvis-staging.service
[[ $(systemctl show -p NoNewPrivileges --value jarvis-staging.service) == yes ]]
[[ $(systemctl show -p ProtectSystem --value jarvis-staging.service) == strict ]]
listeners=$(ss -H -ltn 'sport = :8421' | awk '{print $4}')
[[ $listeners == '127.0.0.1:8421' ]]
nginx -t
echo 'Staging host permissions, service hardening and loopback binding verified.'
