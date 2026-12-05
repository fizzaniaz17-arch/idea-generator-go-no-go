# Default-deny platform network boundaries

**Status:** Proposed; policy probes, rollback, and HPA metrics pass; load-driven scale-out is untested.

**Context:** Application pods need internal service discovery, while only the
tools service should make outbound HTTPS requests.

**Decision:** Apply default-deny policies, allow DNS and same-namespace service
traffic, and grant public HTTPS egress only to tools. Set readiness and
liveness probes plus CPU/memory requests and limits on deployed services.
Configure CPU-based HPAs for gateway, scorer, and verdict.

**Evidence:** The live policy test confirmed gateway HTTPS egress is blocked and
tools HTTPS egress is allowed. A controlled unavailable-image rollout was
reverted to the prior gateway image and the gateway returned to 2/2 Ready.
After containerd recovery and stabilization, the API and etcd are ready,
metrics-server serves node metrics, HPAs report CPU targets, and all ten
service readiness probes pass. A load-induced HPA scale-out was not exercised
because the host has limited remaining resource headroom.
