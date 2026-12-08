#!/usr/bin/env bash
IMAGE=paylink-app

# 1) save the running image as "previous"
if docker image inspect "$IMAGE:latest" >/dev/null 2>&1; then
  docker tag "$IMAGE:latest" "$IMAGE:previous"
fi

# 2) build and start the new version
docker compose up -d --build || { echo "Build failed"; bash scripts/rollback.sh; exit 1; }

# 3) wait for the health check (up to 60 seconds)
for i in $(seq 1 30); do
  status=$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q app)" 2>/dev/null)
  if [ "$status" = "healthy" ]; then
    echo "Deploy OK: app is healthy"
    exit 0
  fi
  sleep 2
done

echo "Deploy FAILED: app not healthy, rolling back"
bash scripts/rollback.sh
exit 1