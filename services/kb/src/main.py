from fastapi import FastAPI

app = FastAPI(title="Knowledge Base")
CARDS = [
    {"id":"card_8f21","name":"ExampleApp","summary":"Devtools product","problem":"Export is slow","customer":"Engineering teams","niche_tags":["devtools"],"stage":"launched","source":"hackernews","url":"https://news.ycombinator.com/","text":"Export is slow for large workspaces"},
]

@app.post("/search")
def search(payload: dict):
    query = payload.get("query", "").lower()
    matches = [card for card in CARDS if query in " ".join(str(v) for v in card.values()).lower()]
    return {"items": [{"evidence_id": f"{card['id']}#c0","card_id":card["id"],"quote":card["text"],"source":card["source"],"url":card["url"],"retrieved_at":"2026-12-02"} for card in (matches or CARDS)]}

@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready(): return {"status":"ready"}
