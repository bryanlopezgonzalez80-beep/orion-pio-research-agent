from scripts import live_check


class Resp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        return self.payload


def test_crossref_check_uses_doi_from_crossref_itself():
    calls = []

    def get(url, params=None):
        calls.append(params["filter"])
        if params["filter"] == "update-type:retraction":
            return Resp({"message": {"items": [{"DOI": "10.5555/notice", "update-to": [{"DOI": "10.5555/original", "type": "retraction"}]}]}})
        return Resp({"message": {"items": [{"DOI": "10.5555/notice", "update-to": [{"DOI": "10.5555/original", "type": "retraction"}]}]}})

    assert "10.5555/original" in live_check.check_crossref_retractions(get=get)
    assert calls == ["update-type:retraction", "updates:10.5555/original"]


def test_checks_report_failures_without_stopping():
    results = [
        live_check._check("a", lambda: "bien"),
        live_check._check("b", lambda: (_ for _ in ()).throw(RuntimeError("caído"))),
    ]
    assert [r["status"] for r in results] == ["ok", "fail"]
    assert "RuntimeError: caído" in results[1]["detail"]
    table = live_check.summary_markdown(results)
    assert "| a | ✅ | bien |" in table and "| b | ❌ |" in table


def test_health_and_search_checks():
    assert live_check.check_api_health("u", get=lambda url, timeout: Resp({"status": "ok"})) == "estado ok"
    for payload, status in (({"status": "degraded"}, 200), ({}, 503)):
        try:
            live_check.check_api_health("u", get=lambda url, timeout: Resp(payload, status))
        except RuntimeError:
            pass
        else:
            raise AssertionError("debió fallar")
    assert live_check.check_eric(search=lambda *a, **k: [{"title": "Uno"}]).startswith("1 resultado")
    try:
        live_check.check_openaire(search=lambda *a, **k: [])
    except RuntimeError as exc:
        assert "OpenAIRE" in str(exc)
