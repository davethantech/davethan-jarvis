#!/usr/bin/env bash
set -euo pipefail

root=/opt/jarvis-staging
unit=jarvis-staging.service

if [[ ${JARVIS_STAGING_CONFIRM:-} != isolated || $EUID -ne 0 ]]; then
    echo 'Run as root on the dedicated staging host with JARVIS_STAGING_CONFIRM=isolated.' >&2
    exit 2
fi
[[ -f /etc/jarvis-staging/app.env && ! -L /etc/jarvis-staging/app.env ]]
[[ $(stat -c '%u:%a' /etc/jarvis-staging/app.env) == 0:600 ]]
id jarvis-staging >/dev/null
install -d -m 0755 "$root/releases"
exec 9>"$root/release.lock"
flock -n 9

switch_to() {
    local release=$1
    ln -s "$release" "$root/current.new"
    mv -Tf "$root/current.new" "$root/current"
}

current=$(readlink -f "$root/current" || true)
case ${1:-} in
    install)
        [[ $# -eq 3 && $3 =~ ^[0-9a-f]{40}$ ]]
        source=$(realpath -e -- "$2")
        sha=$3
        git -C "$source" -c safe.directory="$source" cat-file -e "$sha^{commit}"
        release="$root/releases/$sha"
        [[ ! -e $release ]]
        install -d -m 0755 "$release"
        git -C "$source" -c safe.directory="$source" archive "$sha" | tar -x -C "$release"
        interpreter=${JARVIS_STAGING_PYTHON:-/usr/bin/python3.12}
        [[ $interpreter == /* && -x $interpreter ]]
        "$interpreter" -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 12))'
        "$interpreter" -m venv "$release/.venv"
        "$release/.venv/bin/python" -m pip install -r "$release/requirements.txt"
        ;;
    rollback)
        [[ $# -eq 2 && $2 =~ ^[0-9a-f]{40}$ ]]
        release="$root/releases/$2"
        [[ -x $release/.venv/bin/python && -x $current/.venv/bin/python ]]
        migration_versions() {
            (cd "$1" && .venv/bin/python -c 'from persistence import MIGRATIONS; print([v for v, _ in MIGRATIONS])')
        }
        if [[ $(migration_versions "$release") != "$(migration_versions "$current")" ]]; then
            echo 'Schema differs. Restore a compatible staging backup before rolling back.' >&2
            exit 3
        fi
        ;;
    *)
        echo 'Usage: staging-release.sh install CHECKOUT FULL_SHA | rollback FULL_SHA' >&2
        exit 2
        ;;
esac

install -m 0644 "$release/deploy/$unit" "/etc/systemd/system/$unit"
for worker in jarvis-staging-agent.service jarvis-staging-delivery.service jarvis-staging-delivery.timer \
        jarvis-staging-archive.service jarvis-staging-archive.timer \
        jarvis-staging-collector@.service jarvis-staging-collector@.timer; do
    if [[ -f $release/deploy/$worker ]]; then
        install -m 0644 "$release/deploy/$worker" "/etc/systemd/system/$worker"
    fi
done
systemctl daemon-reload
switch_to "$release"
if ! systemctl restart "$unit" ||
   ! curl --silent --show-error --fail --retry 12 --retry-connrefused --retry-delay 1 \
       --max-time 5 http://127.0.0.1:8421/api/health; then
    echo 'Staging activation failed. Inspect the journal and verify schema compatibility before rolling back.' >&2
    exit 1
fi
