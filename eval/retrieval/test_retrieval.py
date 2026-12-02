from services.kb.src.main import search


def test_retrieval_returns_evidence_ids():
    result = search({"query": "export"})
    assert result["items"]
    assert all(item["evidence_id"].startswith("card_") for item in result["items"])
