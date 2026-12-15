from __future__ import annotations

from dataclasses import dataclass

import pytest


@dataclass
class FakeResponse:
    payload: object = None
    text: str = ""
    error: Exception | None = None

    def raise_for_status(self):
        if self.error:
            raise self.error

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """Keep every test away from production data, reports, secrets, and APIs."""
    data_path = tmp_path / "data-store.db"
    platform_path = tmp_path / "platform-store.db"
    monkeypatch.setenv("PIO_DB_PATH", str(data_path))
    monkeypatch.setenv("ORION_DB_PATH", str(platform_path))
    for name in (
        "OPENAI_API_KEY",
        "OPENALEX_API_KEY",
        "SEMANTIC_SCHOLAR_API_KEY",
        "NCBI_API_KEY",
        "NCBI_EMAIL",
        "ORION_OPENALEX_QUERIES_PER_RUN",
        "ORION_BACKFILL_MONTHS_PER_RUN",
        "ORION_BACKFILL_TARGET_MONTHS_PER_RUN",
        "ORION_BACKFILL_FLOOR_YEAR",
        "COURTLISTENER_API_TOKEN",
        "DATABASE_URL",
        "ORION_API_KEY",
        "ORION_API_KEY_SECONDARY",
        "ORION_ALLOWED_ORIGINS",
        "ORION_ENV",
        "ORION_RATE_LIMIT_SEARCH_PER_MINUTE",
        "ORION_RATE_LIMIT_WRITE_PER_MINUTE",
        "ORION_RATE_LIMIT_READ_PER_MINUTE",
        "ORION_GEO_PR_QUERIES_PER_RUN",
        "ORION_GEO_US_QUERIES_PER_RUN",
        "ORION_GEO_LATAM_QUERIES_PER_RUN",
        "ORION_GEO_RUNTIME_SECONDS",
        "ORION_LIVE_SWEEP_RUNTIME_SECONDS",
        "CORE_API_KEY",
        "PSYCINFO_API_ENABLED", "PSYCINFO_API_KEY", "PSYCINFO_API_AUTHORIZED",
        "SCOPUS_API_ENABLED", "SCOPUS_API_KEY", "SCOPUS_API_AUTHORIZED",
        "WOS_API_ENABLED", "WOS_API_KEY", "WOS_API_AUTHORIZED",
        "PROQUEST_API_ENABLED", "PROQUEST_API_KEY", "PROQUEST_API_AUTHORIZED",
        "ORION_INSTITUTION_NAME", "ORION_OPENURL_BASE", "ORION_OPENURL_ENABLED",
        "ORION_CITATION_MAX_DEPTH", "ORION_CITATION_MAX_NODES",
        "ORION_CITATION_MIN_RELEVANCE",
    ):
        monkeypatch.delenv(name, raising=False)

    # Never call Crossref from the suite; retraction tests inject a fake fetch.
    monkeypatch.setenv("ORION_RETRACTION_CHECKS_PER_RUN", "0")

    import data_store

    monkeypatch.setattr(data_store, "DB_PATH", data_path)

    # API status responses are intentionally cached in production, but each
    # test owns a separate temporary database and must not inherit prior state.
    try:
        from orion_api.routes import radar as radar_route

        monkeypatch.setattr(radar_route, "_STATUS_CACHE", None)
        monkeypatch.setattr(radar_route, "_STATUS_CACHE_AT", 0.0)
    except ImportError:
        pass


@pytest.fixture
def sample_paper():
    return {
        "id": "doi:10.1234/orion",
        "title": "Liderazgo y seguridad psicológica",
        "authors": "Ana Pérez, John Doe",
        "year": 2025,
        "published_date": "2025-04-03",
        "source": "OpenAlex",
        "journal": "Revista PIO",
        "work_type": "article",
        "doi": "10.1234/orion",
        "url": "https://doi.org/10.1234/orion",
        "abstract": "Evidencia sobre liderazgo, equipos y seguridad psicológica.",
        "topics": "leadership, psychological safety",
        "discovered_via": "OpenAlex",
        "cited_by_count": 7,
        "relevance_score": 12.5,
    }


@pytest.fixture
def fake_response():
    return FakeResponse
