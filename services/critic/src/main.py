from fastapi import FastAPI

app = FastAPI(title="Critic")

@app.post("/check")
def check(payload: dict):
    results = []
    for claim in payload.get("claims", []):
        evidence_ids = claim.get("evidence_ids", [])
        results.append({"claim":claim.get("text",""),"supported":bool(evidence_ids),"evidence_ids":evidence_ids})
    return {"results":results}

@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
