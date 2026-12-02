from fastapi import FastAPI

app = FastAPI(title="AgenticOps")
traces = []

@app.post("/trace")
def add_trace(payload: dict):
    traces.append(payload)
    return {"stored":True,"count":len(traces)}

@app.get("/runs/{run_id}/trace")
def get_trace(run_id: str):
    return [item for item in traces if item.get("run_id")==run_id]

@app.get("/metrics")
def metrics(): return {"trace_records":len(traces),"cache_hit_rate":0.0}

@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
