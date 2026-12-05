#!/usr/bin/env sh
set -eu

TAG="${1:?Usage: sh scripts/deploy_k8s.sh <tag> <image-prefix>}"
IMAGE_PREFIX="${2:?Usage: sh scripts/deploy_k8s.sh <tag> <image-prefix>}"
NAMESPACE="${NAMESPACE:-idea-validator}"
SERVICES="gateway kb scorer verdict critic agentops ideation niche orchestrator tools"
UPDATED=0

rollback_on_failure() {
  status=$?
  trap - EXIT
  if [ "$status" -ne 0 ] && [ "$UPDATED" -eq 1 ]; then
    echo "Deployment failed; rolling back application deployments in ${NAMESPACE}." >&2
    for service in $SERVICES; do
      kubectl rollout undo "deployment/${service}" --namespace "$NAMESPACE" \
        || echo "Rollback failed for ${service}; inspect its rollout history." >&2
    done
  fi
  exit "$status"
}
trap rollback_on_failure EXIT

kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/config.yaml
kubectl apply -f k8s/network-policy.yaml
kubectl apply -f k8s/storage.yaml
kubectl rollout status statefulset/postgres --namespace "$NAMESPACE" --timeout=180s
kubectl rollout status deployment/redis --namespace "$NAMESPACE" --timeout=120s
kubectl apply -f k8s/gateway.yaml
kubectl apply -f k8s/services.yaml
kubectl apply -f k8s/autoscaling.yaml

UPDATED=1
for service in $SERVICES; do
  kubectl set image "deployment/${service}" \
    "${service}=${IMAGE_PREFIX}/${service}:${TAG}" \
    --namespace "$NAMESPACE"
done

for service in $SERVICES; do
  kubectl rollout status "deployment/${service}" \
    --namespace "$NAMESPACE" \
    --timeout=180s
done
