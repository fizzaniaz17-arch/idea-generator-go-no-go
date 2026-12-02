# Use one deployable unit per module

**Status:** Accepted

**Context:** Kubernetes must run the system as separate modules.

**Decision:** FastAPI services share schemas and engine code but have separate Dockerfiles and Kubernetes deployments.

**Tradeoff:** A monorepo simplifies coordination; module boundaries remain explicit.
