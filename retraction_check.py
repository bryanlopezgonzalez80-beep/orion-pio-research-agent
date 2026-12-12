"""Verificación gratuita de retractaciones y correcciones con Crossref.

Crossref publica avisos editoriales (retractación, corrección, expresión de
preocupación) como registros propios que apuntan al DOI original mediante el
campo ``update-to``. Desde 2023 incluye además los datos de Retraction Watch
(``source: retraction-watch``). Este módulo consulta
``/works?filter=updates:{doi}`` para cada DOI y actualiza
``retraction_status`` y ``correction_status``.

Reglas de honestidad:
- Solo se marca RETRACTED, EXPRESSION_OF_CONCERN o CORRECTED cuando Crossref
  devuelve un aviso que apunta exactamente a ese DOI.
- Si no hay aviso, el estado se queda como estaba (normalmente UNKNOWN): la
  ausencia de aviso en Crossref no prueba que el artículo esté libre de problemas.
- Los artículos sin DOI no se pueden verificar por esta vía.

Coste: API pública y gratuita de Crossref. Ritmo prudente (1 petición/segundo
por defecto) y ``mailto`` cuando ``CROSSREF_EMAIL`` está configurado.
"""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Callable, Iterable

CURSOR_KEY = "retraction_check_cursor"
LAST_RUN_KEY = "retraction_check_last_run"
DEFAULT_CHECKS_PER_RUN = 100
CROSSREF_WORKS = "https://api.crossref.org/works"

RETRACTION_TYPES = {"retraction", "withdrawal", "removal", "partial_retraction"}
CONCERN_TYPES = {"expression_of_concern"}
CORRECTION_TYPES = {"correction", "erratum", "corrigendum", "addendum", "clarification"}


def checks_per_run() -> int:
    raw = os.getenv("ORION_RETRACTION_CHECKS_PER_RUN", "").strip()
    if not raw:
        return DEFAULT_CHECKS_PER_RUN
    try:
        return max(0, min(int(raw), 1000))
    except ValueError:
        return DEFAULT_CHECKS_PER_RUN


def normalize_doi(value: object) -> str:
    doi = str(value or "").strip().casefold()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    return doi.strip()


def _norm_type(value: object) -> str:
    return str(value or "").strip().casefold().replace("-", "_").replace(" ", "_")


def classify_notices(doi: str, items: Iterable[dict]) -> dict:
    """Resume los avisos de Crossref que apuntan a ``doi``.

    Devuelve ``retraction_status`` (RETRACTED, EXPRESSION_OF_CONCERN o None),
    ``correction_status`` (CORRECTED o None) y la lista de avisos usados como
    evidencia (DOI del aviso, tipo, fuente y fecha), para poder citarlos.
    """
    target = normalize_doi(doi)
    retraction = None
    correction = None
    notices: list[dict] = []
    for item in items or []:
        for update in item.get("update-to") or []:
            if normalize_doi(update.get("DOI")) != target:
                continue
            kind = _norm_type(update.get("type"))
            if kind in RETRACTION_TYPES:
                retraction = "RETRACTED"
            elif kind in CONCERN_TYPES and retraction != "RETRACTED":
                retraction = "EXPRESSION_OF_CONCERN"
            elif kind in CORRECTION_TYPES:
                correction = "CORRECTED"
            else:
                continue
            updated = update.get("updated") or {}
            parts = (updated.get("date-parts") or [[None]])[0] if isinstance(updated, dict) else [None]
            notices.append({
                "notice_doi": normalize_doi(item.get("DOI")),
                "type": kind,
                "source": str(update.get("source") or ""),
                "date": "-".join(f"{int(p):02d}" if i else str(int(p)) for i, p in enumerate(parts) if p) or None,
            })
    return {"retraction_status": retraction, "correction_status": correction, "notices": notices}


def fetch_notices(doi: str, *, get: Callable | None = None) -> list[dict]:
    """Pide a Crossref los avisos editoriales que actualizan ``doi``."""
    if get is None:
        from research_agent import _get as get
    params = {"filter": f"updates:{normalize_doi(doi)}", "rows": 20}
    email = os.getenv("CROSSREF_EMAIL", "").strip()
    if email:
        params["mailto"] = email
    message = get(CROSSREF_WORKS, params=params).json().get("message", {})
    return list(message.get("items") or [])


def _papers_after(con, cursor: str, limit: int) -> list[dict]:
    rows = con.execute(
        "SELECT id, doi FROM papers WHERE doi IS NOT NULL AND doi<>'' AND id>? ORDER BY id LIMIT ?",
        (cursor, limit),
    ).fetchall()
    return [{"id": row["id"], "doi": row["doi"]} for row in rows]


def _apply(con, paper_id: str, result: dict) -> bool:
    sets, params = [], []
    if result["retraction_status"]:
        sets.append("retraction_status=?")
        params.append(result["retraction_status"])
    if result["correction_status"]:
        sets.append("correction_status=?")
        params.append(result["correction_status"])
    if not sets:
        return False
    params.append(paper_id)
    con.execute(f"UPDATE papers SET {', '.join(sets)}, updated_at=CURRENT_TIMESTAMP WHERE id=?", params)
    return True


def run_retraction_checks(
    *,
    limit: int | None = None,
    fetch: Callable[[str], list[dict]] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    pause_seconds: float | None = None,
) -> dict:
    """Revisa por turnos un bloque de artículos con DOI.

    Un cursor guardado en ``orion_settings`` hace que cada ejecución continúe
    donde terminó la anterior, así que todo el corpus se revisa con el tiempo
    sin exceder el ritmo de la API. No cambia el esquema de la base de datos.
    """
    from data_store import connect
    from platform_store import get_setting, set_setting

    limit = checks_per_run() if limit is None else max(0, int(limit))
    summary = {"checked": 0, "retracted": 0, "concern": 0, "corrected": 0, "errors": [], "updated": [], "wrapped": False}
    if limit == 0:
        summary["disabled"] = True
        return summary
    fetch = fetch or fetch_notices
    if pause_seconds is None:
        pause_seconds = 0.4 if os.getenv("CROSSREF_EMAIL", "").strip() else 1.0

    cursor = str(get_setting(CURSOR_KEY, "") or "")
    con = connect()
    try:
        batch = _papers_after(con, cursor, limit)
        if len(batch) < limit and cursor:
            summary["wrapped"] = True
            seen = {p["id"] for p in batch}
            batch += [p for p in _papers_after(con, "", limit - len(batch)) if p["id"] not in seen]
        for index, paper in enumerate(batch):
            if index:
                sleep(pause_seconds)
            try:
                result = classify_notices(paper["doi"], fetch(paper["doi"]))
            except Exception as exc:  # una caída de red no detiene el radar
                summary["errors"].append(f"{paper['doi']}: {type(exc).__name__}")
                continue
            summary["checked"] += 1
            cursor = paper["id"]
            if _apply(con, paper["id"], result):
                con.commit()
                summary["updated"].append({"id": paper["id"], "doi": paper["doi"], **result})
                if result["retraction_status"] == "RETRACTED":
                    summary["retracted"] += 1
                elif result["retraction_status"] == "EXPRESSION_OF_CONCERN":
                    summary["concern"] += 1
                if result["correction_status"] == "CORRECTED":
                    summary["corrected"] += 1
    finally:
        con.close()
    set_setting(CURSOR_KEY, cursor)
    set_setting(LAST_RUN_KEY, {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "checked": summary["checked"], "retracted": summary["retracted"],
        "concern": summary["concern"], "corrected": summary["corrected"],
        "errors": len(summary["errors"]),
    })
    return summary


if __name__ == "__main__":  # pragma: no cover - uso manual
    import json

    print(json.dumps(run_retraction_checks(), ensure_ascii=False, indent=2))
