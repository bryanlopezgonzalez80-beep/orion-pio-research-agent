"""Verificación en vivo de lo que no se puede probar con respuestas simuladas.

Solo lee. No escribe en ninguna base de datos ni usa APIs de pago.

Comprobaciones:
- crossref_retractions: pide a Crossref un aviso real de retractación
  (filtro documentado ``update-type:retraction``) y comprueba que
  ``retraction_check`` lo reconoce al consultar el DOI original. No usa DOI
  inventados: el DOI sale de la propia respuesta de Crossref.
- eric / openaire: una búsqueda pequeña con los adaptadores nuevos.
- api_health: ``GET /health`` del servidor en producción.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Callable

DEFAULT_HEALTH_URL = "https://orion-pio-api.onrender.com/health"


def _check(name: str, fn: Callable[[], str]) -> dict:
    started = time.perf_counter()
    try:
        detail = fn()
        status = "ok"
    except Exception as exc:  # cada fallo se informa sin detener las demás
        detail = f"{type(exc).__name__}: {str(exc)[:200]}"
        status = "fail"
    return {"check": name, "status": status, "detail": detail, "seconds": round(time.perf_counter() - started, 2)}


def check_crossref_retractions(get=None) -> str:
    import retraction_check
    from research_agent import _get

    get = get or _get
    params = {"filter": "update-type:retraction", "rows": 5}
    if os.getenv("CROSSREF_EMAIL", "").strip():
        params["mailto"] = os.environ["CROSSREF_EMAIL"].strip()
    items = get(retraction_check.CROSSREF_WORKS, params=params).json().get("message", {}).get("items") or []
    targets = [u.get("DOI") for item in items for u in item.get("update-to") or [] if retraction_check._norm_type(u.get("type")) == "retraction" and u.get("DOI")]
    if not targets:
        raise RuntimeError("Crossref no devolvió avisos de retractación con DOI de destino.")
    target = targets[0]
    result = retraction_check.classify_notices(target, retraction_check.fetch_notices(target, get=get))
    if result["retraction_status"] != "RETRACTED":
        raise RuntimeError(f"El aviso existe pero la consulta updates:{target} no lo reconoció.")
    return f"Retractación reconocida para {target} ({len(result['notices'])} aviso(s))."


def check_eric(search=None) -> str:
    from research_agent import search_eric

    papers = (search or search_eric)("training transfer", days=3650, per_page=3)
    if not papers:
        raise RuntimeError("ERIC respondió sin resultados.")
    return f"{len(papers)} resultado(s); primero: {papers[0]['title'][:80]}"


def check_openaire(search=None) -> str:
    from research_agent import search_openaire

    papers = (search or search_openaire)("psychological safety", days=3650, per_page=3)
    if not papers:
        raise RuntimeError("OpenAIRE respondió sin resultados.")
    return f"{len(papers)} resultado(s); primero: {papers[0]['title'][:80]}"


def check_api_health(url: str, get=None) -> str:
    import requests

    response = (get or requests.get)(url, timeout=90)
    if response.status_code != 200:
        raise RuntimeError(f"/health respondió {response.status_code}.")
    body = response.json()
    if str(body.get("status", "")).lower() not in {"ok", "healthy"}:
        raise RuntimeError(f"/health indica estado {body.get('status')!r}.")
    return f"estado {body.get('status')}"


def run(health_url: str) -> list[dict]:
    return [
        _check("crossref_retractions", check_crossref_retractions),
        _check("eric", check_eric),
        _check("openaire", check_openaire),
        _check("api_health", lambda: check_api_health(health_url)),
    ]


def summary_markdown(results: list[dict]) -> str:
    lines = ["## Verificación en vivo de Orión", "", "| Comprobación | Estado | Detalle | Segundos |", "|---|---|---|---|"]
    for r in results:
        icon = "✅" if r["status"] == "ok" else "❌"
        lines.append(f"| {r['check']} | {icon} | {r['detail'].replace('|', '/')} | {r['seconds']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--health-url", default=os.getenv("ORION_HEALTH_URL") or DEFAULT_HEALTH_URL)
    args = parser.parse_args(argv)
    results = run(args.health_url)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary_markdown(results))
    return 0 if all(r["status"] == "ok" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
