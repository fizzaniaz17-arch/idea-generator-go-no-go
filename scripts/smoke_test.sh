#!/usr/bin/env sh
set -eu
kubectl rollout status deploy/gateway -n idea-validator --timeout=120s
kubectl get pods -n idea-validator
