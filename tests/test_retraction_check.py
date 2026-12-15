"""Retraction checks use injected Crossref responses; no network access."""
import data_store
import platform_store
import retraction_check


def _notice(target, kind, source="publisher", notice="10.9/notice"):
    return {"DOI": notice, "update-to": [{
        "DOI": target, "type": kind, "source": source,
        "updated": {"date-parts": [[2024, 3, 7]]},
    }]}


def test_classify_retraction_concern_and_correction():
    items = [_notice("10.1/A", "retraction", "retraction-watch"), _notice("10.1/a", "correction")]
    result = retraction_check.classify_notices("https://doi.org/10.1/a", items)
    assert result["retraction_status"] == "RETRACTED"
    assert result["correction_status"] == "CORRECTED"
    assert result["notices"][0] == {"notice_doi": "10.9/notice", "type": "retraction",
                                    "source": "retraction-watch", "date": "2024-03-07"}

    concern = retraction_check.classify_notices("10.1/b", [_notice("10.1/b", "expression_of_concern")])
    assert concern["retraction_status"] == "EXPRESSION_OF_CONCERN"


def test_notices_for_other_dois_or_unknown_types_are_ignored():
    items = [_notice("10.1/other", "retraction"), _notice("10.1/a", "new_version")]
    result = retraction_check.classify_notices("10.1/a", items)
    assert result == {"retraction_status": None, "correction_status": None, "notices": []}


def test_fetch_notices_uses_updates_filter_and_mailto(monkeypatch):
    monkeypatch.setenv("CROSSREF_EMAIL", "ops@example.org")
    calls = []

    class Response:
        def json(self):
            return {"message": {"items": [{"DOI": "10.9/n"}]}}

    def fake_get(url, params=None):
        calls.append((url, params))
        return Response()

    assert retraction_check.fetch_notices("doi:10.1/A", get=fake_get) == [{"DOI": "10.9/n"}]
    assert calls == [("https://api.crossref.org/works",
                      {"filter": "updates:10.1/a", "rows": 20, "mailto": "ops@example.org"})]


def test_checks_per_run_env(monkeypatch):
    monkeypatch.setenv("ORION_RETRACTION_CHECKS_PER_RUN", "")
    assert retraction_check.checks_per_run() == 100
    monkeypatch.setenv("ORION_RETRACTION_CHECKS_PER_RUN", "abc")
    assert retraction_check.checks_per_run() == 100
    monkeypatch.setenv("ORION_RETRACTION_CHECKS_PER_RUN", "5000")
    assert retraction_check.checks_per_run() == 1000
    monkeypatch.setenv("ORION_RETRACTION_CHECKS_PER_RUN", "0")
    assert retraction_check.run_retraction_checks() ["disabled"] is True


def _seed(n):
    data_store.upsert_papers([
        {"id": f"doi:10.1/p{i}", "title": f"Retraction rotation sample paper number {i}", "doi": f"10.1/p{i}",
         "source": "Crossref", "published_date": "2024-01-01"}
        for i in range(n)
    ])


def test_run_updates_only_matching_papers_and_rotates_cursor():
    _seed(3)
    fetched = []

    def fake_fetch(doi):
        fetched.append(doi)
        if doi == "10.1/p1":
            return [_notice(doi, "retraction")]
        if doi == "10.1/p2":
            raise TimeoutError("slow")
        return []

    first = retraction_check.run_retraction_checks(limit=2, fetch=fake_fetch, sleep=lambda s: None)
    assert first["checked"] == 2 and first["retracted"] == 1 and first["errors"] == []
    retracted = data_store.list_papers(retraction_status="RETRACTED")
    rows = retracted["items"] if isinstance(retracted, dict) else retracted
    assert [r["doi"] for r in rows] == ["10.1/p1"]

    second = retraction_check.run_retraction_checks(limit=2, fetch=fake_fetch, sleep=lambda s: None)
    assert second["wrapped"] is True
    assert second["errors"] == ["10.1/p2: TimeoutError"]
    assert fetched == ["10.1/p0", "10.1/p1", "10.1/p2", "10.1/p0"]
    last = platform_store.get_setting(retraction_check.LAST_RUN_KEY)
    assert last["checked"] == 1 and last["errors"] == 1


def test_absence_of_notice_keeps_unknown():
    _seed(1)
    retraction_check.run_retraction_checks(limit=5, fetch=lambda doi: [], sleep=lambda s: None)
    paper = data_store.get_paper("doi:10.1/p0")
    assert paper["retraction_status"] == "UNKNOWN"


def test_favorites_are_checked_first_and_reported(tmp_path, monkeypatch):
    _seed(6)
    data_store.set_favorite("doi:10.1/p5", True)
    fetched = []

    def fake_fetch(doi):
        fetched.append(doi)
        return [_notice(doi, "retraction")] if doi == "10.1/p5" else []

    summary = retraction_check.run_retraction_checks(limit=4, fetch=fake_fetch, sleep=lambda s: None)
    assert fetched[0] == "10.1/p5" and len(fetched) == 4
    assert summary["favorites_checked"] == 1 and summary["retracted"] == 1
    flagged = retraction_check.flagged_library()
    assert [(p["id"], p["retraction_status"]) for p in flagged] == [("doi:10.1/p5", "RETRACTED")]

    from fastapi.testclient import TestClient
    from orion_api.main import create_app

    client = TestClient(create_app())
    body = client.get("/api/v1/library/flagged", headers={"X-Orion-API-Key": "test-orion-key"}).json()
    assert body["count"] == 1 and body["items"][0]["doi"] == "10.1/p5"


def test_daily_report_lists_flagged_library(tmp_path, monkeypatch):
    import daily_agent

    monkeypatch.setattr(daily_agent, "REPORTS", tmp_path)
    monkeypatch.setattr(daily_agent, "verify_database_backend", lambda: "sqlite")
    monkeypatch.setattr(daily_agent, "core_daily_sweep", lambda: {"live": {}, "backfill": {}, "geography": {}})
    monkeypatch.setattr(daily_agent, "alerts_due", lambda: [])
    monkeypatch.setattr(daily_agent, "flagged_library", lambda: [
        {"id": "doi:10.1/x", "title": "Retracted study", "doi": "10.1/x", "retraction_status": "RETRACTED", "correction_status": "UNKNOWN"}])
    daily_agent.main(core_only=True)
    report = next(tmp_path.glob("daily_*.md")).read_text(encoding="utf-8")
    assert "Artículos de tu biblioteca con aviso editorial" in report
    assert "**RETRACTADO** · Retracted study · https://doi.org/10.1/x" in report
