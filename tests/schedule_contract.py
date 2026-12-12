"""Contrato de horarios: las pruebas siguen ops/schedules.json.

Un workflow en pausa no puede tener `schedule:`; uno activo debe tener
exactamente los cron declarados. Así ninguna tarea se reactiva por accidente
y ningún horario desaparece sin que el contrato lo diga.
"""
from __future__ import annotations

import json
from pathlib import Path

CONTRACT_PATH = Path("ops/schedules.json")
WORKFLOW_DIRECTORY = Path(".github/workflows")
VALID_STATES = {"paused", "active"}


def load_contract() -> dict[str, dict]:
    raw = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    return {name: entry for name, entry in raw.items() if not name.startswith("_")}


def assert_schedule(filename: str) -> None:
    contract = load_contract()
    assert filename in contract, f"{filename} no está declarado en {CONTRACT_PATH}"
    entry = contract[filename]
    state = entry.get("state")
    crons = entry.get("cron") or []
    assert state in VALID_STATES, f"Estado inválido para {filename}: {state!r}"
    assert crons, f"{filename} debe conservar su horario de referencia"
    text = (WORKFLOW_DIRECTORY / filename).read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text, f"{filename} debe poder lanzarse a mano"
    active_lines = [
        line.strip() for line in text.splitlines() if not line.lstrip().startswith("#")
    ]
    has_schedule = any(line.startswith("schedule:") for line in active_lines)
    if state == "paused":
        assert not has_schedule, (
            f"{filename} tiene 'schedule:' pero {CONTRACT_PATH} lo declara en pausa"
        )
    else:
        assert has_schedule, f"{filename} está activo pero no tiene 'schedule:'"
        for cron in crons:
            assert f'- cron: "{cron}"' in active_lines, (
                f"{filename} está activo pero le falta cron: \"{cron}\""
            )
