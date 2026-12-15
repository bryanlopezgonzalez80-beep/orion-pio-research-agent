"""Estimación de minutos de GitHub Actions usados este mes en este repositorio.

GitHub cerró en 2025 los endpoints de uso por workflow ("timing"), y la API de
facturación nueva exige un token personal. Este script no necesita secretos:
suma la duración de cada job del mes con el GITHUB_TOKEN del workflow y la
redondea al minuto, como hace la facturación de GitHub.

Limitaciones (dichas tal cual):
- Cuenta solo este repositorio; los 2,000 minutos gratis del plan Free se
  comparten entre todos tus repositorios privados.
- Es una estimación; la cifra oficial está en Settings > Billing.

Si el uso pasa el umbral de aviso, el script termina con error y GitHub envía
el correo de "workflow fallido": esa es la alerta.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone
from typing import Callable

API = "https://api.github.com"


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def job_minutes(job: dict) -> int:
    start, end = _parse(job.get("started_at")), _parse(job.get("completed_at"))
    if not start or not end or end <= start:
        return 0
    return math.ceil((end - start).total_seconds() / 60)


def month_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def estimate(repo: str, get: Callable[[str, dict], dict], now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    since = month_start(now)
    by_workflow: dict[str, int] = {}
    runs_seen = 0
    page = 1
    while True:
        data = get(f"{API}/repos/{repo}/actions/runs", {"created": f">={since.date().isoformat()}", "per_page": 100, "page": page})
        runs = data.get("workflow_runs") or []
        for run in runs:
            runs_seen += 1
            jobs_page = 1
            while True:
                jobs = get(f"{API}/repos/{repo}/actions/runs/{run['id']}/jobs", {"per_page": 100, "page": jobs_page}).get("jobs") or []
                minutes = sum(job_minutes(job) for job in jobs)
                name = run.get("name") or str(run.get("workflow_id"))
                by_workflow[name] = by_workflow.get(name, 0) + minutes
                if len(jobs) < 100:
                    break
                jobs_page += 1
        if len(runs) < 100:
            break
        page += 1
    return {"month": since.strftime("%Y-%m"), "runs": runs_seen, "minutes": sum(by_workflow.values()),
            "by_workflow": dict(sorted(by_workflow.items(), key=lambda kv: -kv[1]))}


def verdict(result: dict, limit: int, warn_ratio: float) -> tuple[bool, str]:
    used = result["minutes"]
    threshold = math.floor(limit * warn_ratio)
    if used >= threshold:
        return False, f"Uso estimado {used} min de {limit} ({used / limit:.0%}); pasa el aviso de {warn_ratio:.0%}."
    return True, f"Uso estimado {used} min de {limit} ({used / limit:.0%}); por debajo del aviso de {warn_ratio:.0%}."


def _github_get(token: str) -> Callable[[str, dict], dict]:
    import requests

    def get(url: str, params: dict) -> dict:
        response = requests.get(url, params=params, timeout=30, headers={
            "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"})
        response.raise_for_status()
        return response.json()

    return get


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=int(os.getenv("ORION_ACTIONS_MINUTES_LIMIT", "2000")))
    parser.add_argument("--warn-ratio", type=float, default=float(os.getenv("ORION_ACTIONS_WARN_RATIO", "0.8")))
    args = parser.parse_args(argv)
    repo, token = os.getenv("GITHUB_REPOSITORY", ""), os.getenv("GITHUB_TOKEN", "")
    if not repo or not token:
        print("Faltan GITHUB_REPOSITORY o GITHUB_TOKEN.")
        return 2
    result = estimate(repo, _github_get(token))
    ok, message = verdict(result, args.limit, args.warn_ratio)
    print(json.dumps({**result, "ok": ok, "message": message}, ensure_ascii=False, indent=2))
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(f"## Minutos de GitHub Actions ({result['month']})\n\n{message}\n\n| Workflow | Minutos |\n|---|---|\n")
            handle.writelines(f"| {name} | {mins} |\n" for name, mins in result["by_workflow"].items())
            handle.write("\nEstimación solo de este repositorio. La cifra oficial está en Settings > Billing.\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
