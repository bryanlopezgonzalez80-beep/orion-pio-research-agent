"""Alertas del servidor para que el sitio sincronice las suyas.

El radar diario ya procesa ``orion_alerts`` (``daily_agent.alerts_due``). Con
esta ruta el sitio puede registrar aquí las alertas que el usuario crea, de
modo que se ejecuten solas cada día o cada semana. Crear es idempotente por
consulta y dominio, y pausar nunca borra datos.
"""
from fastapi import APIRouter, Depends, HTTPException, status

import platform_store

from ..dependencies import require_read_quota, require_write_quota
from ..schemas.alerts import AlertCreate, AlertResponse

router = APIRouter(prefix="/alerts", tags=["alerts"])


def _public(alert: dict, *, created: bool = False) -> dict:
    return {
        "id": int(alert["id"]), "name": alert["name"], "query": alert["query"],
        "domain": alert["domain"], "cadence": alert["cadence"],
        "enabled": bool(alert["enabled"]), "last_run": alert.get("last_run"),
        "created_at": alert["created_at"], "created": created,
    }


@router.get("", response_model=list[AlertResponse], dependencies=[Depends(require_read_quota)])
def list_alerts() -> list[dict]:
    return [_public(a) for a in platform_store.get_alerts()]


@router.post("", response_model=AlertResponse, dependencies=[Depends(require_write_quota)])
def create_alert(request: AlertCreate) -> dict:
    existing = platform_store.find_alert(request.query, request.domain)
    if existing:
        if not existing["enabled"]:
            existing = platform_store.set_alert_enabled(existing["id"], True)
        return _public(existing)
    alert_id = platform_store.create_alert(
        request.name or request.query, request.query, request.domain, (), request.cadence,
    )
    created = next(a for a in platform_store.get_alerts() if int(a["id"]) == int(alert_id))
    return _public(created, created=True)


@router.post(
    "/{alert_id}/pause", response_model=AlertResponse,
    dependencies=[Depends(require_write_quota)],
)
def pause_alert(alert_id: int) -> dict:
    alert = platform_store.set_alert_enabled(alert_id, False)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    return _public(alert)
