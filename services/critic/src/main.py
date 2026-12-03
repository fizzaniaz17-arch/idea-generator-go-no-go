from fastapi import FastAPI
from services.common.schemas import CriticRequest
from .guardrails import check_claim

app = FastAPI(title="Critic")

@app.post("/check")
def check(payload: CriticRequest):
    evidence = [item.model_dump() for item in payload.evidence]
    results = []
    for claim in payload.claims:
        results.append({
            "claim": claim.text,
            **check_claim(claim.text, claim.evidence_ids, evidence),
        })
    return {"results":results}

@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
