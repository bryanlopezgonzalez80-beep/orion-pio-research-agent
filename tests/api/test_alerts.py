from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

import platform_store
from orion_api.config import get_settings
from orion_api.main import create_app
from tests.api.test_security import PRODUCTION_KEY, production_environment

pytestmark = pytest.mark.integration
H = {"X-Orion-API-Key": "test-orion-key"}


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def test_alerts_require_api_key_in_production():
    client = TestClient(create_app(get_settings(environ=production_environment())), raise_server_exceptions=False)
    assert client.get("/api/v1/alerts").status_code == 401
    assert client.post("/api/v1/alerts", json={"query": "burnout"}).status_code == 401
    ok = client.get("/api/v1/alerts", headers={"X-Orion-API-Key": PRODUCTION_KEY})
    assert ok.status_code == 200 and ok.json() == []


def test_create_is_idempotent_and_feeds_daily_radar(client):
    first = client.post("/api/v1/alerts", headers=H, json={"query": "  Psychological   safety ", "cadence": "weekly"})
    assert first.status_code == 200
    body = first.json()
    assert body["created"] is True and body["query"] == "Psychological safety"
    assert body["name"] == "Psychological safety" and body["cadence"] == "weekly"

    again = client.post("/api/v1/alerts", headers=H, json={"query": "psychological safety"})
    assert again.json()["id"] == body["id"] and again.json()["created"] is False
    assert len(client.get("/api/v1/alerts", headers=H).json()) == 1
    assert [a["id"] for a in platform_store.alerts_due()] == [body["id"]]


def test_pause_keeps_alert_and_create_reenables(client):
    alert = client.post("/api/v1/alerts", headers=H, json={"query": "employee engagement"}).json()
    paused = client.post(f"/api/v1/alerts/{alert['id']}/pause", headers=H)
    assert paused.status_code == 200 and paused.json()["enabled"] is False
    assert platform_store.alerts_due() == []
    assert len(client.get("/api/v1/alerts", headers=H).json()) == 1

    revived = client.post("/api/v1/alerts", headers=H, json={"query": "Employee engagement"}).json()
    assert revived["id"] == alert["id"] and revived["enabled"] is True
    assert client.post("/api/v1/alerts/999/pause", headers=H).status_code == 404


@pytest.mark.parametrize("payload", [
    {"query": "ab"}, {"query": "x" * 301}, {"query": "burnout", "cadence": "hourly"},
    {"query": "burnout", "domain": "openai"},
])
def test_invalid_alerts_are_rejected(client, payload):
    assert client.post("/api/v1/alerts", headers=H, json=payload).status_code == 422
