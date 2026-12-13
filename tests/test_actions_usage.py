from datetime import datetime, timezone

from scripts import actions_usage


def test_job_minutes_round_up_like_billing():
    assert actions_usage.job_minutes({"started_at": "2026-12-01T10:00:00Z", "completed_at": "2026-12-01T10:00:05Z"}) == 1
    assert actions_usage.job_minutes({"started_at": "2026-12-01T10:00:00Z", "completed_at": "2026-12-01T10:12:00Z"}) == 12
    assert actions_usage.job_minutes({"started_at": None, "completed_at": None}) == 0


def test_estimate_sums_jobs_per_workflow_for_this_month():
    seen = []

    def get(url, params):
        seen.append((url.rsplit("/", 1)[-1], params))
        if url.endswith("/actions/runs"):
            return {"workflow_runs": [{"id": 1, "name": "Daily"}, {"id": 2, "name": "Daily"}, {"id": 3, "name": "Backup"}]}
        run_id = url.split("/runs/")[1].split("/")[0]
        mins = {"1": 30, "2": 20, "3": 5}[run_id]
        return {"jobs": [{"started_at": "2026-12-01T00:00:00Z", "completed_at": f"2026-12-01T00:{mins:02d}:00Z"}]}

    result = actions_usage.estimate("o/r", get, now=datetime(2026, 12, 13, tzinfo=timezone.utc))
    assert seen[0] == ("runs", {"created": ">=2026-12-01", "per_page": 100, "page": 1})
    assert result == {"month": "2026-12", "runs": 3, "minutes": 55, "by_workflow": {"Daily": 50, "Backup": 5}}


def test_verdict_threshold():
    assert actions_usage.verdict({"minutes": 1599}, 2000, 0.8)[0] is True
    ok, message = actions_usage.verdict({"minutes": 1600}, 2000, 0.8)
    assert ok is False and "80%" in message
