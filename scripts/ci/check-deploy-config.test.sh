#!/usr/bin/env bash
# MLink-170: on a server the dashboard is reachable only through the host's Caddy, so its port stays on loopback.
# Docker's published ports bypass ufw. Usage: bash scripts/ci/check-deploy-config.test.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
file=deploy/docker-compose.frontend.yml
if ! grep -Eq '^ +- "127\.0\.0\.1:\$\{FRONTEND_HOST_PORT:-8081\}:8080"$' "$file"; then
  echo "FAIL: $file must publish the dashboard on 127.0.0.1 only" >&2
  exit 1
fi
if ! grep -q 'restart: unless-stopped' "$file"; then
  echo "FAIL: $file must bring the dashboard back after a reboot" >&2
  exit 1
fi
workflow=.github/workflows/container-security.yml
for needle in \
  'cancel-in-progress: false' \
  'load-deploy-secrets' \
  'deploy-frontend' \
  'wait-for-api-staging' \
  'live-auth-smoke-staging' \
  '--job deploy-staging' \
  '--job smoke-staging'; do
  if ! grep -Fq -- "$needle" "$workflow"; then
    echo "FAIL: $workflow must contain: $needle" >&2
    exit 1
  fi
done
for job in deploy-staging smoke-staging wait-for-api-staging; do
  condition="$(awk -v job="$job" '$0 == "  " job ":" { active=1; next } active && /^    if:/ { print; exit }' "$workflow")"
  if [[ "$condition" != *"github.ref == 'refs/heads/staging'"* \
      || "$condition" == *"refs/heads/master"* || "$condition" == *"refs/heads/main"* ]]; then
    echo "FAIL: $job must run only from the staging ref" >&2
    exit 1
  fi
done
grep -Fq 'fetch-vault-deploy-secrets.sh' .github/actions/load-deploy-secrets/action.yml || {
  echo "FAIL: the loader action must call the Vault helper" >&2
  exit 1
}
if grep -Eq '^  (deploy-prod|promote-staging-to-prod)|^[[:space:]]+environment: production' "$workflow"; then
  echo "FAIL: independent production jobs must be absent" >&2
  exit 1
fi
echo "deploy config: staging is gated and independent production jobs are absent"
