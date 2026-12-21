#!/usr/bin/env bash
# Runs on the EC2 instance as root. The deploy job sends it through SSM.
# To go back to an older image by hand, run it with that image:
#   sudo AWS_REGION=... IMAGE_URI=<registry>/<repository>:<old commit sha> bash /opt/paperquery/remote-deploy.sh
set -euo pipefail

: "${AWS_REGION:?}" "${IMAGE_URI:?}"
export HOME="${HOME:-/root}"

app_dir=/opt/paperquery
compose_file="$app_dir/docker-compose.prod.yml"
container=paperquery
health_url=http://127.0.0.1:8000/metrics

start() {
  IMAGE_URI="$1" docker compose --progress quiet -f "$compose_file" up -d --force-recreate
}

wait_until_healthy() {
  local deadline=$((SECONDS + 120))
  while ((SECONDS < deadline)); do
    if curl -fs --max-time 5 -o /dev/null "$health_url"; then
      return 0
    fi
    sleep 3
  done
  return 1
}

if [[ ! -s "$app_dir/.env" ]]; then
  echo "ERROR: $app_dir/.env is missing or empty. Nothing was changed."
  exit 1
fi

# 1. Record what is running now, for rollback. The image ID is kept as well as the tag,
#    because re-running a deploy of the same commit moves the tag to a new image.
previous_image=""
previous_id=""
if [[ "$(docker container inspect -f '{{.State.Running}}' "$container" 2>/dev/null)" == "true" ]]; then
  previous_image="$(docker container inspect -f '{{.Config.Image}}' "$container")"
  previous_id="$(docker container inspect -f '{{.Image}}' "$container")"
fi
echo "Running now: ${previous_image:-nothing}"

# 2. Pull the new image. If this fails, the running container is not affected.
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "${IMAGE_URI%%/*}"
docker pull -q "$IMAGE_URI"

# 3. Switch to the new compose file and restart
if [[ -f "$compose_file" ]]; then
  cp "$compose_file" "$compose_file.previous"
fi
if [[ -f "$compose_file.new" ]]; then
  mv "$compose_file.new" "$compose_file"
fi

# 4. Check it, and roll back if it does not answer
if start "$IMAGE_URI" && wait_until_healthy; then
  echo "Deployed $IMAGE_URI"
  docker image prune -af >/dev/null || true
  exit 0
fi

echo "ERROR: $IMAGE_URI did not become healthy. Last 50 log lines:"
docker logs --tail 50 "$container" 2>&1 || true

if [[ -z "$previous_image" ]]; then
  echo "There is no previous version to roll back to. Stopping the container."
  docker stop "$container" >/dev/null || true
  exit 1
fi

echo "Rolling back to $previous_image"
docker tag "$previous_id" "$previous_image"
if [[ -f "$compose_file.previous" ]]; then
  cp "$compose_file.previous" "$compose_file"
fi
if start "$previous_image" && wait_until_healthy; then
  echo "Rollback succeeded. The previous version is running."
else
  echo "ERROR: the rollback is not healthy either. Check the instance."
fi
exit 1
