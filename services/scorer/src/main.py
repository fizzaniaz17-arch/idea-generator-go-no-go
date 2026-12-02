from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Scoring Model")

class ScoreInput(BaseModel):
    rubric: dict
    idea: dict
    evidence: list[dict]

@app.post("/score")
def score(payload: ScoreInput):
    evidence_ids = [e["evidence_id"] for e in payload.evidence]
    dimension = payload.rubric.get("dimension","demand_pain")
    return {"dimension":dimension,"score":3.5 if evidence_ids else 0,"confidence":0.7 if evidence_ids else 0.2,"evidence_ids":evidence_ids,"features":{"n_sources":len(evidence_ids)},"reason":"Evidence-backed heuristic score.","rubric_version":payload.rubric.get("version","r1"),"model":"scorer-lora@v2"}

@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
