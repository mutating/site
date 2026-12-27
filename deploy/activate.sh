#!/usr/bin/env bash
# Root-owned activation wrapper, installed by Ansible. Application code runs as throng.
set -euo pipefail
release_id="${1:?Usage: mutating-activate RELEASE_ID [activate|sync-site|rotate|rotate-plan]}"
phase="${2:-activate}"
[[ "$release_id" =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}$ ]] || exit 2
[[ "$phase" =~ ^(activate|sync-site|rotate|rotate-plan)$ && $# -le 2 ]] || exit 2
deploy_root="/opt/mutating"
if [[ "$phase" == rotate* ]]; then
  rotation_args=(--expected-current "$release_id")
  if [[ "$phase" == rotate ]]; then rotation_args+=(--apply); fi
  exec /usr/bin/python3 /usr/local/lib/mutating/rotate_deployments.py "${rotation_args[@]}"
fi
server_env="/etc/throng/throng.env"
backup_script="/usr/local/lib/mutating/sqlite_backup.py"
release="$deploy_root/releases/$release_id"
[[ -d "$release" && -f "$release/site/public/index.html" && -r "$server_env" ]] || { echo "Missing release or server environment." >&2; exit 2; }
[[ "$(realpath "$release")" == "$release" ]] || { echo "Release must not be a symlink." >&2; exit 2; }

activation_log() {
  printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$1" || true
}

publish_site() {
  activation_log 'Publishing the static site'
  if [[ -L "$deploy_root/compute/live" && -f "$release/deploy/compute_release.py" ]]; then
    runuser -u "$(stat -c %U "$deploy_root/compute")" -- \
      "$release/platform/api/.venv/bin/python" "$release/deploy/compute_release.py" \
      --sync "$release/site/public" /var/www/mutating.tech
  else
    rsync --archive --checksum --delete-delay --delay-updates --no-links \
      --chmod=D755,F644 "$release/site/public/" /var/www/mutating.tech/
  fi
}

activation_log 'Waiting for the deployment lock'
exec 9>"$deploy_root/deploy.lock"
flock --exclusive --wait 1200 9
if [[ "$phase" == sync-site ]]; then
  [[ "$(readlink -f "$deploy_root/current")" == "$release" ]] || { echo "Release is no longer current." >&2; exit 2; }
  publish_site
  exit 0
fi
if [[ -n "${MUTATING_EXPECTED_CURRENT:-}" && "$(readlink -f "$deploy_root/current")" != "$MUTATING_EXPECTED_CURRENT" ]]; then
  echo "The active release changed during preparation; inspect it before activating this release." >&2
  exit 2
fi
backup_id="$release_id-$(date -u +%Y%m%dT%H%M%S)"
maintenance=(runuser -u throng -- "$release/platform/api/.venv/bin/python")
activation_log 'Checking free space for the SQLite backup'
if ! "${maintenance[@]}" "$backup_script" check-space "$backup_id" --env-file "$server_env"; then
  echo "Backup space check failed; the current service was not stopped." >&2
  exit 1
fi
activation_log 'Stopping the service'
was_running=false
if systemctl is-active --quiet throng.service; then was_running=true; fi
systemctl stop throng.service
activation_log 'Creating the SQLite backup'
if ! "${maintenance[@]}" "$backup_script" backup "$backup_id" --env-file "$server_env"; then
  echo "Backup failed; migrations were not started." >&2
  if $was_running; then systemctl start throng.service; fi
  exit 1
fi
activation_log 'Applying database migrations'
if ! "${maintenance[@]}" "$release/deploy/run.py" migrate --env-file "$server_env"; then
  echo "Migration failed; restoring the pre-migration SQLite backup." >&2
  # All writers remain stopped, so restoring cannot lose newly accepted requests.
  "${maintenance[@]}" "$backup_script" restore "$backup_id" --env-file "$server_env"
  if $was_running; then systemctl start throng.service; fi
  exit 1
fi

activation_log 'Switching to the new release and starting the service'
ln -sfn "$release" "$deploy_root/current.next"
mv -Tf "$deploy_root/current.next" "$deploy_root/current"
systemctl reset-failed throng.service
systemctl start throng.service
activation_log 'Waiting for API and dashboard readiness'
# The controller can take several minutes to catch up after a long maintenance
# window. Do not stop a running service just because readiness is slow: that
# turns a transient delay into an outage. Leave it running for inspection.
deadline=$((SECONDS + 900))
while (( SECONDS < deadline )); do
  if curl --fail --silent --max-time 2 http://127.0.0.1:8000/health/ready --output /dev/null \
    && curl --fail --silent --max-time 2 http://127.0.0.1:8001/login --output /dev/null; then
    publish_site
    printf 'Deployed %s; SQLite backup: %s\n' "$release_id" "$backup_id"
    exit 0
  fi
  sleep 1
done
if systemctl is-active --quiet throng.service; then
  echo "Startup did not become ready within the activation window; throng.service is left running for inspection." >&2
else
  echo "Startup did not become ready within the activation window; throng.service is not active." >&2
fi
journalctl --unit throng.service --no-pager --lines 100 >&2
echo "Release: $release; backup: $backup_id. Inspect before retrying systemctl start throng." >&2
# Preserve the migrated database: the new API may already have accepted writes.
exit 1
