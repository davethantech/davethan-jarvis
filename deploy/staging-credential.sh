#!/usr/bin/env bash
set -euo pipefail
umask 077

[[ ${JARVIS_STAGING_CONFIRM:-} == isolated && $EUID -eq 0 && $# -ge 2 ]]
name=$1
shift
[[ $name =~ ^(JARVIS_[A-Z0-9_]+|OPENAI_API_KEY|GOOGLE_CLIENT_SECRET|N8N_API_KEY|MAIL_USERNAME|MAIL_PASSWORD)$ ]]
for unit in "$@"; do
    case $unit in
        jarvis-staging.service|jarvis-staging-agent.service|jarvis-staging-delivery.service|jarvis-staging-archive.service) ;;
        *)
            [[ $unit =~ ^jarvis-staging-collector@(WF02|WF08|WF09|WF10|WF11|WF12|WF13|WF14|WF16|WF17|WF18|WF19|WF20)\.service$ ]] ||
                { echo 'Unit is not a Jarvis staging service.' >&2; exit 2; }
            ;;
    esac
done

directory=/etc/jarvis-staging/credentials
install -d -m 0700 "$directory"
exec 9>"$directory/rotation.lock"
flock -n 9
temporary=$(mktemp -d "$directory/.rotate.XXXXXXXX")
trap 'rm -f -- "$temporary/new.cred"; rmdir -- "$temporary"' EXIT
systemd-creds encrypt --with-key=host --name="$name" - "$temporary/new.cred"
systemd-creds decrypt --name="$name" "$temporary/new.cred" - >/dev/null
destination="$directory/$name.cred"
[[ ! -L $destination ]]
if [[ -f $destination ]]; then
    cp -p -- "$destination" "$directory/$name.previous.cred"
fi
mv -Tf -- "$temporary/new.cred" "$destination"
for unit in "$@"; do
    dropin="/etc/systemd/system/$unit.d"
    install -d -m 0755 "$dropin"
    printf '[Service]\nLoadCredentialEncrypted=%s:%s\n' "$name" "$destination" > "$dropin/credential-$name.conf"
done
systemctl daemon-reload
echo 'Credential staged and decryptable. Restart the named staging services to load it.'
