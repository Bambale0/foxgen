#!/usr/bin/env bash
set -Eeuo pipefail

LOCK_FILE="${HAPPYFOX_DOCKER_PRUNE_LOCK_FILE:-/run/lock/happyfox-docker-prune.lock}"
MAX_AGE="${HAPPYFOX_DOCKER_PRUNE_MAX_AGE:-120h}"

exec 9>"$LOCK_FILE"
flock -n 9 || {
  echo "happyfox_docker_prune outcome=skipped reason=already_running"
  exit 0
}

echo "happyfox_docker_prune stage=start max_age=$MAX_AGE"
df -h / | tail -n 1 | awk '{print "happyfox_docker_prune stage=disk_before used="$3" available="$4" use_percent="$5}'
docker system df || true

# This host runs multiple projects. Only remove stopped Foxgen containers and
# unused Foxgen release images; never touch other projects, named volumes, or
# the shared BuildKit cache.
docker container prune -f --filter "until=$MAX_AGE" --filter "label=com.docker.compose.project=foxgen"
docker container prune -f --filter "until=$MAX_AGE" --filter "label=com.docker.compose.project=foxgen-happyfox"
docker image prune -af --filter "until=$MAX_AGE" --filter "label=org.opencontainers.image.source=https://github.com/Bambale0/foxgen"

df -h / | tail -n 1 | awk '{print "happyfox_docker_prune stage=disk_after used="$3" available="$4" use_percent="$5}'
docker system df || true
echo "happyfox_docker_prune stage=finish outcome=success max_age=$MAX_AGE"
