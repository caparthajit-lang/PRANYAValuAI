"""SQLAlchemy ORM models. SQLite for the capstone; portable to PostgreSQL."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(30), default="preparer")  # preparer | reviewer | admin
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    contact_person: Mapped[str | None] = mapped_column(String(120))
    contact_email: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"))
    name: Mapped[str] = mapped_column(String(200))
    registration_no: Mapped[str | None] = mapped_column(String(60))  # CIN where applicable
    sector: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str] = mapped_column(String(60), default="India")
    currency: Mapped[str] = mapped_column(String(10), default="INR")
    listed: Mapped[bool] = mapped_column(Boolean, default=False)
    ticker: Mapped[str | None] = mapped_column(String(40))
    shares_outstanding: Mapped[float | None] = mapped_column(Float)
    diluted_shares: Mapped[float | None] = mapped_column(Float)
    face_value: Mapped[float | None] = mapped_column(Float)
    capital_structure_notes: Mapped[str | None] = mapped_column(Text)
    data_permissions: Mapped[str | None] = mapped_column(Text)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    title: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str | None] = mapped_column(Text)
    basis_of_value: Mapped[str | None] = mapped_column(String(120))
    premise_of_value: Mapped[str | None] = mapped_column(String(120))
    valuation_date: Mapped[date] = mapped_column(Date)
    report_date: Mapped[date | None] = mapped_column(Date)
    subject_interest: Mapped[str | None] = mapped_column(Text)
    framework: Mapped[str | None] = mapped_column(String(200))
    intended_users: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(10), default="INR")
    unit: Mapped[str] = mapped_column(String(20), default="lakhs")
    valuer_details: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id"))
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    file_type: Mapped[str] = mapped_column(String(10))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    doc_class: Mapped[str | None] = mapped_column(String(60))
    periods_detected: Mapped[str | None] = mapped_column(String(200))
    unit_detected: Mapped[str | None] = mapped_column(String(30))
    audited_status: Mapped[str | None] = mapped_column(String(30))
    extraction_notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="uploaded")
    uploaded_by: Mapped[str | None] = mapped_column(String(80))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class DocumentChunk(Base):
    """Text chunks with page metadata for source-grounded retrieval (RAG)."""

    __tablename__ = "document_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    assignment_id: Mapped[int] = mapped_column(Integer)
    page_ref: Mapped[str] = mapped_column(String(60))
    text: Mapped[str] = mapped_column(Text)


class ExtractedFinancial(Base):
    __tablename__ = "extracted_financials"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    original_label: Mapped[str] = mapped_column(String(300))
    mapped_item: Mapped[str | None] = mapped_column(String(60))
    period: Mapped[str] = mapped_column(String(20))
    value: Mapped[float | None] = mapped_column(Float)
    raw_text: Mapped[str | None] = mapped_column(String(80))
    unit: Mapped[str | None] = mapped_column(String(20))
    source_ref: Mapped[str] = mapped_column(String(120))
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    review_required: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="extracted")  # extracted|approved|rejected
    extracted_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class FinancialMapping(Base):
    """User-confirmed label -> canonical item mappings (re-used on later extractions)."""

    __tablename__ = "financial_mappings"
    id: Mapped[int] = mapped_column(primary_key=True)
    original_label: Mapped[str] = mapped_column(String(300), unique=True)
    mapped_item: Mapped[str] = mapped_column(String(60))
    created_by: Mapped[str | None] = mapped_column(String(80))


class HistoricalFinancial(Base):
    __tablename__ = "historical_financials"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    period: Mapped[str] = mapped_column(String(20))
    line_item: Mapped[str] = mapped_column(String(60))
    value: Mapped[float] = mapped_column(Float)
    origin: Mapped[str] = mapped_column(String(20))  # extracted|manual|inferred|reclassified
    source_ref: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="approved")
    approved_by: Mapped[str | None] = mapped_column(String(80))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class NormalisationAdjustment(Base):
    __tablename__ = "normalisation_adjustments"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    period: Mapped[str] = mapped_column(String(20))
    line_item: Mapped[str] = mapped_column(String(60))
    amount: Mapped[float] = mapped_column(Float)  # +ve increases normalised EBITDA
    reason: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    approved_by: Mapped[str | None] = mapped_column(String(80))


class ForecastAssumption(Base):
    __tablename__ = "forecast_assumptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    scenario: Mapped[str] = mapped_column(String(20))
    driver: Mapped[str] = mapped_column(String(40))
    year_index: Mapped[int] = mapped_column(Integer)
    value: Mapped[float] = mapped_column(Float)
    rationale: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    approved_by: Mapped[str | None] = mapped_column(String(80))


class ForecastOutput(Base):
    __tablename__ = "forecast_outputs"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    scenario: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class MarketSource(Base):
    __tablename__ = "market_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(String(40), unique=True)
    provider: Mapped[str] = mapped_column(String(120))
    source_name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(300))
    access_method: Mapped[str] = mapped_column(String(80))
    licence_note: Mapped[str | None] = mapped_column(Text)
    health_status: Mapped[str | None] = mapped_column(String(40))
    last_checked: Mapped[datetime | None] = mapped_column(DateTime)


class MarketObservation(Base):
    """A single dated market-data point with full provenance (rf, ERP, CRP, ...)."""

    __tablename__ = "market_observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str | None] = mapped_column(String(40))
    provider: Mapped[str | None] = mapped_column(String(120))
    source_name: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(300))
    access_method: Mapped[str | None] = mapped_column(String(80))
    licence_note: Mapped[str | None] = mapped_column(Text)
    parameter: Mapped[str] = mapped_column(String(60), index=True)
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str | None] = mapped_column(String(10))
    instrument: Mapped[str | None] = mapped_column(String(120))
    tenor: Mapped[str | None] = mapped_column(String(20))
    market: Mapped[str | None] = mapped_column(String(60))
    observation_date: Mapped[date] = mapped_column(Date)
    publication_date: Mapped[date | None] = mapped_column(Date)
    retrieval_timestamp: Mapped[datetime] = mapped_column(DateTime, default=_now)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    methodology: Mapped[str | None] = mapped_column(Text)
    includes_country_risk: Mapped[bool | None] = mapped_column(Boolean)
    raw_file_hash: Mapped[str | None] = mapped_column(String(64))
    validation_status: Mapped[str] = mapped_column(String(30), default="unvalidated")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    entered_by: Mapped[str | None] = mapped_column(String(80))


class MarketDataset(Base):
    """Metadata for a price / level / return time series (index, stock, yield, annual returns)."""

    __tablename__ = "market_datasets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))  # index_price|stock_price|annual_return|yield
    series_key: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str | None] = mapped_column(String(10))
    return_type: Mapped[str | None] = mapped_column(String(30))  # price|total_return
    provider: Mapped[str | None] = mapped_column(String(120))
    source_name: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(300))
    access_method: Mapped[str | None] = mapped_column(String(80))
    licence_note: Mapped[str | None] = mapped_column(Text)
    raw_file_hash: Mapped[str | None] = mapped_column(String(64))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    imported_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    imported_by: Mapped[str | None] = mapped_column(String(80))


class MarketSeriesPoint(Base):
    __tablename__ = "market_series_points"
    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("market_datasets.id"), index=True)
    obs_date: Mapped[date] = mapped_column(Date)
    value: Mapped[float] = mapped_column(Float)


class PeerCompany(Base):
    __tablename__ = "peer_companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(60))
    industry: Mapped[str | None] = mapped_column(String(120))
    levered_beta: Mapped[float | None] = mapped_column(Float)
    beta_period: Mapped[str | None] = mapped_column(String(80))
    market_cap: Mapped[float | None] = mapped_column(Float)
    debt: Mapped[float | None] = mapped_column(Float)
    cash: Mapped[float | None] = mapped_column(Float)
    tax_rate: Mapped[float | None] = mapped_column(Float)
    revenue: Mapped[float | None] = mapped_column(Float)
    ebitda: Mapped[float | None] = mapped_column(Float)
    pat: Mapped[float | None] = mapped_column(Float)
    financial_period: Mapped[str | None] = mapped_column(String(40))
    observation_date: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str | None] = mapped_column(String(300))
    inclusion_rationale: Mapped[str | None] = mapped_column(Text)
    included: Mapped[bool] = mapped_column(Boolean, default=True)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class CapmParameter(Base):
    """Adopted valuation parameter (rf, beta, ERP, premiums, Kd, tax...) with provenance & approval."""

    __tablename__ = "capm_parameters"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    parameter: Mapped[str] = mapped_column(String(40))
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20), default="decimal")
    method: Mapped[str | None] = mapped_column(Text)
    source_name: Mapped[str | None] = mapped_column(String(300))
    source_ref: Mapped[str | None] = mapped_column(String(300))
    observation_date: Mapped[date | None] = mapped_column(Date)
    publication_date: Mapped[date | None] = mapped_column(Date)
    rationale: Mapped[str | None] = mapped_column(Text)
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    override_reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="draft")  # draft|approved|review_required
    entered_by: Mapped[str | None] = mapped_column(String(80))
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    approved_by: Mapped[str | None] = mapped_column(String(80))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    details: Mapped[dict | None] = mapped_column(JSON)


class Working(Base):
    """Saved calculation workings (beta regression, bottom-up beta, CAPM, WACC, DCF, ...)."""

    __tablename__ = "workings"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AssignmentConfig(Base):
    """Per-assignment configuration blocks (dcf, wacc, adjustments, reconciliation, narratives)."""

    __tablename__ = "assignment_configs"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    key: Mapped[str] = mapped_column(String(40))
    value: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    updated_by: Mapped[str | None] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    approved_by: Mapped[str | None] = mapped_column(String(80))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)


class ReportVersion(Base):
    __tablename__ = "report_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|issued
    template: Mapped[str] = mapped_column(String(60))
    snapshot: Mapped[dict] = mapped_column(JSON)
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    docx_path: Mapped[str | None] = mapped_column(String(500))
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    xlsx_path: Mapped[str | None] = mapped_column(String(500))
    qc_result: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    issued_by: Mapped[str | None] = mapped_column(String(80))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime)


class ReportDisclosure(Base):
    __tablename__ = "report_disclosures"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    section: Mapped[str] = mapped_column(String(60))
    text: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(30), default="user")  # user|system_template|ai_draft
    status: Mapped[str] = mapped_column(String(20), default="draft")
    updated_by: Mapped[str | None] = mapped_column(String(80))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(Integer, index=True)
    object_type: Mapped[str] = mapped_column(String(40))
    object_ref: Mapped[str] = mapped_column(String(120))
    decision: Mapped[str] = mapped_column(String(20))  # approved|rejected|revoked
    comment: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(80))
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)
    actor: Mapped[str] = mapped_column(String(80))
    assignment_id: Mapped[int | None] = mapped_column(Integer, index=True)
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str | None] = mapped_column(String(60))
    field: Mapped[str | None] = mapped_column(String(80))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(Text)
    approval_status: Mapped[str | None] = mapped_column(String(30))


class AppSetting(Base):
    __tablename__ = "application_settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
