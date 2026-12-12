"""Transparent evidence-integrity indicators; intentionally no opaque score."""
from __future__ import annotations

import re

PEER_REVIEW_STATES = {"CONFIRMED", "LIKELY", "UNKNOWN", "NOT_PEER_REVIEWED"}
EVIDENCE_TYPES = {
    "META_ANALYSIS", "SYSTEMATIC_REVIEW", "RANDOMIZED_TRIAL", "LONGITUDINAL",
    "QUASI_EXPERIMENTAL", "CROSS_SECTIONAL", "QUALITATIVE", "CASE_STUDY",
    "REVIEW", "THEORETICAL", "PREPRINT", "THESIS", "UNKNOWN",
}


def classify_evidence_type(paper: dict) -> str:
    text = " ".join(str(paper.get(k) or "") for k in ("title", "abstract", "work_type")).casefold()
    # Inglés y español. El orden importa: gana el diseño más fuerte mencionado.
    patterns = (
        ("META_ANALYSIS", r"meta[- ]?analy[sz]|meta[- ]?an[aá]lisis|metan[aá]lisis"),
        ("SYSTEMATIC_REVIEW", r"systematic(?: literature)? review|umbrella review|revisi[oó]n sistem[aá]tica|revisi[oó]n paraguas"),
        ("RANDOMIZED_TRIAL", r"randomi[sz]ed(?: controlled)? trial|\brct\b|ensayo (?:cl[ií]nico )?(?:controlado )?aleatori[sz]ado"),
        ("LONGITUDINAL", r"longitudinal|prospective cohort|cohorte prospectiva|estudio de cohorte"),
        ("QUASI_EXPERIMENTAL", r"quasi[- ]experiment|cuasi[- ]?experiment"),
        ("CROSS_SECTIONAL", r"cross[- ]sectional|estudio transversal|dise[nñ]o transversal"),
        ("QUALITATIVE", r"qualitative|cualitativ"),
        ("CASE_STUDY", r"case stud|estudio de caso"), ("PREPRINT", r"preprint|arxiv"),
        ("THESIS", r"thesis|dissertation|\btesis\b|disertaci[oó]n"),
        ("REVIEW", r"\breview\b|scoping review|revisi[oó]n (?:narrativa|de (?:la )?literatura|de alcance)"),
        ("THEORETICAL", r"theoretical|conceptual paper|ensayo te[oó]rico|art[ií]culo te[oó]rico"),
    )
    return next((label for label, pattern in patterns if re.search(pattern, text)), "UNKNOWN")


DESIGN_LEVEL_NOTE = (
    "Nivel por diseño del estudio. No evalúa riesgo de sesgo ni calidad de ejecución; "
    "para eso hace falta lectura crítica."
)
DESIGN_LEVELS = {
    "META_ANALYSIS": (1, "Nivel 1 · Síntesis: metaanálisis"),
    "SYSTEMATIC_REVIEW": (1, "Nivel 1 · Síntesis: revisión sistemática"),
    "RANDOMIZED_TRIAL": (2, "Nivel 2 · Experimental: ensayo aleatorizado"),
    "QUASI_EXPERIMENTAL": (3, "Nivel 3 · Cuasiexperimental"),
    "LONGITUDINAL": (3, "Nivel 3 · Observacional longitudinal"),
    "CROSS_SECTIONAL": (4, "Nivel 4 · Observacional transversal"),
    "QUALITATIVE": (4, "Nivel 4 · Cualitativo"),
    "CASE_STUDY": (5, "Nivel 5 · Estudio de caso"),
    "REVIEW": (5, "Nivel 5 · Revisión narrativa o de alcance"),
    "THEORETICAL": (5, "Nivel 5 · Teórico o conceptual"),
    "THESIS": (5, "Nivel 5 · Tesis o disertación (diseño por confirmar)"),
    "PREPRINT": (5, "Nivel 5 · Preprint sin revisión por pares"),
}


def design_level(evidence_type: object) -> dict:
    """Jerarquía de evidencia por diseño, transparente y sin puntuación opaca."""
    key = str(evidence_type or "").upper()
    level, label = DESIGN_LEVELS.get(key, (None, "Sin clasificar: el diseño no se detectó en título ni resumen"))
    return {"design_level": level, "design_level_label": label, "design_level_note": DESIGN_LEVEL_NOTE}


def assess_integrity(paper: dict) -> dict:
    source = str(paper.get("source") or "").casefold()
    work_type = str(paper.get("work_type") or "").casefold()
    explicit = str(paper.get("peer_review_status") or "").upper()
    if explicit in {"CONFIRMED", "LIKELY", "NOT_PEER_REVIEWED"}:
        peer_review = explicit
    elif "arxiv" in source or "preprint" in work_type:
        peer_review = "NOT_PEER_REVIEWED"
    elif paper.get("peer_review_confirmed") is True:
        peer_review = "CONFIRMED"
    else:
        peer_review = "UNKNOWN"  # A DOI or index membership is not proof.
    retraction = str(paper.get("retraction_status") or "UNKNOWN").upper()
    correction = str(paper.get("correction_status") or "UNKNOWN").upper()
    flags = list(paper.get("evidence_flags") or [])
    if retraction in {"RETRACTED", "EXPRESSION_OF_CONCERN"}:
        flags.append(retraction)
    return {
        "peer_review_status": peer_review,
        "publication_type": str(paper.get("publication_type") or paper.get("work_type") or ""),
        "retraction_status": retraction,
        "correction_status": correction,
        "doi_verified": bool(paper.get("doi_verified")),
        "metadata_sources_count": max(1, int(paper.get("metadata_sources_count") or 1)),
        "abstract_available": bool(paper.get("abstract")),
        "fulltext_available": bool(paper.get("fulltext_available") or paper.get("pdf_url")),
        "journal_validation_sources": list(paper.get("journal_validation_sources") or []),
        "study_design": classify_evidence_type(paper),
        "evidence_flags": sorted(set(flags)),
    }
