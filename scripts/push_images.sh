#!/usr/bin/env sh
set -eu

TAG="${1:?Usage: sh scripts/push_images.sh <tag> <image-prefix>}"
IMAGE_PREFIX="${2:?Usage: sh scripts/push_images.sh <tag> <image-prefix>}"
SERVICES="gateway kb scorer verdict critic agentops ideation niche orchestrator tools"

for service in $SERVICES; do
  source_image="idea-validator/${service}:${TAG}"
  target_image="${IMAGE_PREFIX}/${service}:${TAG}"
  docker tag "$source_image" "$target_image"
  docker push "$target_image"
done
