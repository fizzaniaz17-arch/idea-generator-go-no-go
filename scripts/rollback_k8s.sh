#!/usr/bin/env sh
set -eu

NAMESPACE="${1:-idea-validator}"
SERVICES="gateway kb scorer verdict critic agentops ideation niche orchestrator tools"
failed=0

for service in $SERVICES; do
  if ! kubectl rollout undo "deployment/${service}" --namespace "$NAMESPACE"; then
    echo "Rollback failed for ${service}; inspect its rollout history." >&2
    failed=1
  fi
done

if [ "$failed" -ne 0 ]; then
  exit 1
fi

for service in $SERVICES; do
  kubectl rollout status "deployment/${service}" \
    --namespace "$NAMESPACE" \
    --timeout=180s
done
