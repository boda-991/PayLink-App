#!/usr/bin/env bash
IMAGE=paylink-app

if ! docker image inspect "$IMAGE:previous" >/dev/null 2>&1; then
  echo "No previous image to roll back to"
  exit 1
fi

docker tag "$IMAGE:previous" "$IMAGE:latest"
docker compose up -d --no-build
echo "Rolled back to previous image"