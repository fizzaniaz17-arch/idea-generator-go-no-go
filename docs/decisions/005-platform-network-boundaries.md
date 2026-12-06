# Default-deny platform network boundaries

**Status:** Network-policy probes and rollback passed in the recorded local run.
HPA scale-out and current cluster health remain unverified.

**Context:** Application pods need internal service discovery, while only the
tools service should make outbound HTTPS requests.

**Decision:** Apply default-deny policies, allow DNS and same-namespace service
traffic, and grant public HTTPS egress only to tools. Set readiness and
liveness probes plus CPU/memory requests and limits on deployed services.
Configure CPU-based HPAs for gateway, scorer, and verdict.

**Evidence:** The recorded live policy test confirmed gateway HTTPS egress is
blocked and tools HTTPS egress is allowed. A controlled unavailable-image
rollout was reverted to the prior gateway image and the gateway returned to 2/2
Ready. Metrics-server and HPA targets were briefly available during the
2026-12-05 run, but later cluster checks could not reach Kubernetes. No
load-induced scale-out was performed. See
[`validation-evidence.md`](../validation-evidence.md) for timestamps and
limitations.
