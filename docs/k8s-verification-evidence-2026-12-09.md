# Kubernetes Verification Evidence — 2026-12-09

Verified against an isolated local Minikube cluster (`friend-k8s`, `v1.39.0`, Kubernetes `v1.37.0`, `docker` driver, `calico` CNI, `metrics-server`, `storage-provisioner`) built from branch `feat/complete-gpu-qlora-and-gaps` using locally built images tagged `idea-validator/<service>:v1.0.0`. The ephemeral `friend-k8s` cluster was stopped and `kubectl` context restored afterward.

## 1. Readiness Smoke Test (`scripts/smoke_test.py`)

All 10 application deployments rolled out and passed `/ready`:

```text
gateway: ready
kb: ready
scorer: ready
verdict: ready
critic: ready
agentops: ready
ideation: ready
niche: ready
orchestrator: ready
tools: ready
```

## 2. NetworkPolicy Egress Verification (`scripts/test_network_policy.py`)

With Calico CNI enforcing `default-deny-all`, `allow-same-namespace`, `allow-dns`, `allow-ingress-controller-to-gateway`, and `allow-tools-public-https`:

```text
PASS: gateway egress to api.github.com:443 is denied
PASS: tools egress to api.github.com:443 is allowed
```

## 3. Workloads, CronJob, and Evaluation Job (`kubectl get pods,svc,hpa,cronjob,job -n idea-validator -o wide`)

```text
NAME                                READY   STATUS      RESTARTS      AGE   IP               NODE
pod/agentops-5d8b56988d-qb6jp       1/1     Running     0             26s   10.244.236.208   friend-k8s
pod/critic-5c4655567c-cll8m         1/1     Running     0             26s   10.244.236.205   friend-k8s
pod/gateway-8bd9d949d-2vswl         1/1     Running     0             26s   10.244.236.198   friend-k8s
pod/gateway-8bd9d949d-4rtln         1/1     Running     1 (22s ago)   26s   10.244.236.199   friend-k8s
pod/ideation-696584d4cd-xm8wp       1/1     Running     0             26s   10.244.236.206   friend-k8s
pod/kb-764f5587db-lwvwx             1/1     Running     0             26s   10.244.236.202   friend-k8s
pod/niche-bb6d7d684-4b8c7           1/1     Running     0             26s   10.244.236.207   friend-k8s
pod/orchestrator-7c677ffbc7-trwsw   1/1     Running     0             26s   10.244.236.209   friend-k8s
pod/postgres-0                      1/1     Running     0             98s   10.244.236.194   friend-k8s
pod/redis-5fd96d8bcb-4879f          1/1     Running     0             98s   10.244.236.193   friend-k8s
pod/retrieval-verdict-eval-9gzwd    0/1     Completed   0             25s   10.244.236.211   friend-k8s
pod/scorer-6655ff4dd5-4plqd         1/1     Running     0             26s   10.244.236.201   friend-k8s
pod/scorer-6655ff4dd5-hdf4w         1/1     Running     0             26s   10.244.236.200   friend-k8s
pod/tools-7c8c866c8c-bfrf9          1/1     Running     0             25s   10.244.236.210   friend-k8s
pod/verdict-664bdbffd8-k8x5b        1/1     Running     0             26s   10.244.236.203   friend-k8s
pod/verdict-664bdbffd8-xb7sp        1/1     Running     0             26s   10.244.236.204   friend-k8s
```

`job.batch/retrieval-verdict-eval` output (`Complete 1/1` in 7s):

```json
{
  "mean_reciprocal_rank_at_5": 1.0,
  "query_count": 20,
  "recall_at_5": 1.0
}
```

`cronjob.batch/ingestion-schedule` scheduled (`0 2 * * *`, `concurrencyPolicy: Forbid`, image `idea-validator/tools:v1.0.0`).

## 4. Metrics API and HorizontalPodAutoscaler Targets

After `metrics-server` (`v0.9.0`) became ready:

```text
=== KUBECTL TOP NODES ===
NAME         CPU(cores)   CPU(%)   MEMORY(bytes)   MEMORY(%)
friend-k8s   192m         0%       2303Mi          14%

=== KUBECTL TOP PODS ===
NAME                            CPU(cores)   MEMORY(bytes)
agentops-5d8b56988d-qb6jp       2m           47Mi
critic-5c4655567c-cll8m         2m           40Mi
gateway-8bd9d949d-m5t6s         3m           52Mi
gateway-8bd9d949d-ql9x7         3m           52Mi
ideation-696584d4cd-xm8wp       5m           46Mi
kb-764f5587db-lwvwx             5m           46Mi
niche-bb6d7d684-4b8c7           5m           46Mi
orchestrator-7c677ffbc7-trwsw   2m           41Mi
postgres-0                      5m           34Mi
redis-5fd96d8bcb-4879f          6m           4Mi
scorer-6655ff4dd5-4plqd         2m           44Mi
scorer-6655ff4dd5-hdf4w         2m           44Mi
tools-7c8c866c8c-bfrf9          2m           46Mi
verdict-664bdbffd8-k8x5b        2m           40Mi
verdict-664bdbffd8-xb7sp        2m           40Mi

=== HPA ===
NAME      REFERENCE            TARGETS       MINPODS   MAXPODS   REPLICAS   AGE
gateway   Deployment/gateway   cpu: 3%/70%   2         6         2          3m42s
scorer    Deployment/scorer    cpu: 2%/70%   2         5         2          3m42s
verdict   Deployment/verdict   cpu: 2%/70%   2         5         2          3m42s
```

Note: Live CPU targets are verified; load-induced scale-out above 70% was not triggered.

## 5. Controlled Gateway Rollout and Rollback

1. Updated `deployment/gateway` image to `idea-validator/gateway:v1.0.1` -> `deployment "gateway" successfully rolled out`.
2. Executed `kubectl rollout undo deployment/gateway -n idea-validator` -> `deployment "gateway" rolled back` -> `deployment "gateway" successfully rolled out`.
3. Verified restored container image: `idea-validator/gateway:v1.0.0`.
