"""Pydantic schemas shared by every layer and by the API."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

DocKind = Literal["note", "discharge_summary", "lab_report", "fhir", "csv"]
FactType = Literal[
    "medication", "problem", "allergy", "lab", "test_order", "vital", "social", "encounter", "procedure", "demographic"
]
Assertion = Literal["present", "negated", "historical", "family", "hypothetical"]


class Document(BaseModel):
    doc_id: str
    patient_id: str
    kind: DocKind = "note"
    title: str = ""
    date: Optional[str] = None  # ISO yyyy-mm-dd
    author: str = ""
    text: str
    source_file: str = ""
    # provenance (uploads / OCR)
    source_type: Literal["text", "ocr", "structured"] = "text"
    ocr_engine: str = ""  # "local" | "vertex" (see reviewed_by for clinician-corrected transcripts)
    ocr_model: str = ""
    ocr_confidence: Optional[float] = None  # mean line confidence (local OCR only)
    ocr_low_lines: int = 0
    reviewed_by: str = ""
    uploaded: bool = False
    uploaded_by: str = ""
    uploaded_at: str = ""
    original_name: str = ""


class Evidence(BaseModel):
    """L1: one sentence or one table row. Every fact and claim cites these."""

    evidence_id: str  # short, per patient: E1, E2, ...
    doc_id: str
    patient_id: str
    start: int  # char offsets into Document.text
    end: int
    text: str
    section: str = ""
    date: Optional[str] = None
    ocr: bool = False  # text came from OCR
    ocr_conf: Optional[float] = None  # lowest OCR line confidence in this span (None = not scored)


class Check(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class Fact(BaseModel):
    fact_id: str = ""
    patient_id: str
    type: FactType
    name: str  # normalized name (generic drug, canonical problem, lab name...)
    surface: str = ""  # text as written (e.g. brand "Glycomet")
    attrs: dict[str, Any] = Field(default_factory=dict)
    # medication attrs: dose, unit, frequency, route, action (start|continue|stop|change|mention), reason
    # lab attrs: value, unit, flag; problem attrs: icd10; allergy attrs: reaction, none (NKDA)
    assertion: Assertion = "present"
    date: Optional[str] = None
    doc_id: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    extractor: str = "rules"  # rules | llm | fhir | csv
    confidence: float = 1.0
    verified: bool = False
    checks: list[Check] = Field(default_factory=list)


class Claim(BaseModel):
    """L6: one atomic statement in a summary or answer."""

    claim_id: str
    section: str
    text: str
    fact_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    kind: Literal["fact", "not_documented", "abstain"] = "fact"
    status: Literal["verified", "needs_review", "rejected", "unchecked"] = "unchecked"
    checks: list[Check] = Field(default_factory=list)


class Alert(BaseModel):
    alert_id: str
    rule: str
    severity: Literal["high", "medium", "low"]
    subject: str = ""  # canonical drug / test / substance the alert is about
    message: str
    fact_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class MedState(BaseModel):
    name: str
    surface: str = ""
    status: Literal["active", "stopped", "completed", "unclear"]
    dose: str = ""
    frequency: str = ""
    route: str = ""
    since: Optional[str] = None
    last_seen: Optional[str] = None
    stopped_on: Optional[str] = None
    reason: str = ""
    fact_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)


class ProblemState(BaseModel):
    name: str
    icd10: str = ""
    status: Literal["active", "resolved", "historical"] = "active"
    first_seen: Optional[str] = None
    last_seen: Optional[str] = None
    fact_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class TimelineEvent(BaseModel):
    date: Optional[str]
    kind: str
    label: str
    fact_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    doc_id: str = ""


class Summary(BaseModel):
    patient_id: str
    mode: Literal["template", "llm"]
    view: Literal["30s", "2min", "full"] = "2min"
    claims: list[Claim]
    rejected: list[Claim] = Field(default_factory=list)
    model: str = ""
    generated_at: str = ""
