"""Server search parity with the Site: ERIC, OpenAIRE, year and open-access filters."""
from fastapi.testclient import TestClient

import research_agent
from orion_api.main import create_app
from orion_api.services import paper_service, research_service
from orion_platform import ACADEMIC_AUTOMATED, recommended_academic_sources
from source_registry import connection_status, source_registry


def test_eric_parser(monkeypatch, fake_response):
    captured = {}
    payload = {"response": {"docs": [{
        "id": "EJ123", "title": "Training transfer in schools", "author": ["Ruiz, A.", "Soto, B."],
        "publicationdateyear": 2024, "source": "Journal of Learning", "description": "Abstract",
        "publicationtype": ["Journal Articles"], "peerreviewed": "T", "hasfulltext": "T",
        "url": "https://eric.ed.gov/?id=EJ123",
    }, {"id": "", "title": "No id"}]}}

    def fake_get(url, params=None):
        captured.update(url=url, params=params)
        return fake_response(payload)

    monkeypatch.setattr(research_agent, "_get", fake_get)
    papers = research_agent.search_eric("training transfer", days=365, per_page=5)
    assert captured["url"] == "https://api.ies.ed.gov/eric/" and captured["params"]["rows"] == 5
    assert len(papers) == 1
    paper = papers[0]
    assert paper["id"] == "eric:ej123" and paper["source"] == "ERIC" and paper["year"] == 2024
    assert paper["authors"] == "Ruiz, A., Soto, B." and paper["oa_url"] == "https://eric.ed.gov/?id=EJ123"
    assert paper["peer_review_status"] == "LIKELY"


def test_openaire_parser_prefers_doi_and_open_links(monkeypatch, fake_response):
    payload = {"results": [{
        "id": "oa::1", "mainTitle": "Psychological safety in teams", "publicationDate": "2023-05-02",
        "pids": [{"scheme": "DOI", "value": "10.1234/ABC"}], "descriptions": ["Text"],
        "authors": [{"fullName": "Ana Pérez"}], "container": {"name": "Teams"},
        "subjects": [{"subject": {"value": "teams"}}], "type": "publication",
        "instances": [{"accessRight": {"label": "OPEN"}, "urls": ["https://repo.example/1"], "refereed": "peerReviewed"}],
    }, {
        "id": "oa::2", "mainTitle": "Closed record", "originalIds": ["10.9999/xyz"], "instances": [],
    }]}
    monkeypatch.setattr(research_agent, "_get", lambda *a, **k: fake_response(payload))
    first, second = research_agent.search_openaire("psychological safety")
    assert first["id"] == "doi:10.1234/abc" and first["oa_url"] == "https://repo.example/1"
    assert first["peer_review_status"] == "LIKELY" and first["year"] == 2023
    assert second["doi"] == "10.9999/xyz" and second["oa_url"] == "" and second["url"] == "https://doi.org/10.9999/xyz"


def test_new_sources_are_opt_in_and_registered():
    assert {"ERIC", "OpenAIRE Graph"} <= set(ACADEMIC_AUTOMATED)
    assert {"ERIC", "OpenAIRE Graph"} <= set(research_agent.SEARCHERS)
    assert "ERIC" not in research_agent.DEFAULT_SOURCES  # daily radar unchanged
    assert "ERIC" not in recommended_academic_sources("training transfer")
    assert connection_status(source_registry()["eric"]) == "active"


def test_apply_filters_years_and_open_access():
    papers = [
        {"id": "a", "year": 2019, "oa_url": "https://x"},
        {"id": "b", "published_date": "2022-03-01"},
        {"id": "c", "published_date": "", "pdf_url": "https://y"},
        {"id": "d", "year": 2024, "access_status": "OPEN"},
    ]
    keep = lambda **kw: [p["id"] for p in research_service.apply_filters(papers, **kw)]
    assert keep() == ["a", "b", "c", "d"]
    assert keep(from_year=2020) == ["b", "d"]
    assert keep(from_year=2018, to_year=2022) == ["a", "b"]
    assert keep(open_access_only=True) == ["a", "c", "d"]


def test_search_applies_filters_and_widens_window(monkeypatch):
    calls = []
    monkeypatch.setattr(paper_service, "list_papers", lambda **kw: [])

    def fake_search(query, **kwargs):
        calls.append(kwargs)
        return {"results": [
            {"id": "doi:10.1/old", "title": "Old leadership study", "year": 2001, "oa_url": "https://o"},
            {"id": "doi:10.1/new", "title": "New leadership study", "year": 2024, "oa_url": "https://n"},
            {"id": "doi:10.1/closed", "title": "Closed leadership study", "year": 2024},
        ], "sources": ["OpenAlex"], "errors": [], "source_meta": []}

    monkeypatch.setattr(research_service, "execute_academic_search", fake_search)
    monkeypatch.setattr(research_service.data_store, "upsert_papers", lambda papers: None)
    result = research_service.search("leadership", 10, days=30, from_year=2000, to_year=2025, open_access_only=True)
    assert sorted(p["id"] for p in result["results"]) == ["doi:10.1/new", "doi:10.1/old"]
    assert calls[0]["days"] > 9000
    assert result["metadata"]["filters"] == {"from_year": 2000, "to_year": 2025, "open_access_only": True}


def test_search_api_validates_year_order(monkeypatch):
    client = TestClient(create_app(), raise_server_exceptions=False)
    headers = {"X-Orion-API-Key": "test-orion-key"}
    bad = client.post("/api/v1/search", headers=headers, json={"query": "burnout", "from_year": 2024, "to_year": 2020})
    assert bad.status_code == 422
    seen = {}
    monkeypatch.setattr(research_service, "search", lambda q, limit, **kw: seen.update(kw) or {
        "query": q, "origin": "research", "results": [], "count": 0, "metadata": {}})
    ok = client.post("/api/v1/search", headers=headers, json={"query": "burnout", "from_year": 2020, "to_year": 2024, "open_access_only": True})
    assert ok.status_code == 200
    assert seen["from_year"] == 2020 and seen["to_year"] == 2024 and seen["open_access_only"] is True
