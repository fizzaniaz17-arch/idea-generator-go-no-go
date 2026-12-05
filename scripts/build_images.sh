#!/usr/bin/env sh
set -eu

TAG="${1:?Usage: sh scripts/build_images.sh <tag>}"
SERVICES="gateway kb scorer verdict critic agentops ideation niche orchestrator tools"

for service in $SERVICES; do
  docker build \
    --tag "idea-validator/${service}:${TAG}" \
    --file "services/${service}/Dockerfile" \
    .
done
