"""Manual CSV/XLSX import of market observations, time series and peer data with provenance."""
from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field

import pandas as pd

OBSERVATION_REQUIRED = ["parameter", "value", "unit", "observation_date", "source_name"]
OBSERVATION_OPTIONAL = ["source_id", "provider", "source_url", "access_method", "licence_note", "currency",
                        "instrument", "tenor", "market", "publication_date", "period_start", "period_end",
                        "methodology", "includes_country_risk", "is_synthetic"]
PEER_COLUMNS = ["name", "country", "industry", "levered_beta", "beta_period", "market_cap", "debt", "cash",
                "tax_rate", "revenue", "ebitda", "pat", "financial_period", "observation_date", "source",
                "inclusion_rationale", "included", "is_synthetic"]


@dataclass
class ImportResult:
    records: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    file_hash: str = ""


def read_table(content: bytes, filename: str) -> pd.DataFrame:
    if filename.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(content))
    return pd.read_csv(io.BytesIO(content), encoding="utf-8-sig")


def _bool(v) -> bool | None:
    if pd.isna(v):
        return None
    return str(v).strip().lower() in ("1", "true", "yes", "y")


def import_observations(content: bytes, filename: str) -> ImportResult:
    res = ImportResult(file_hash=hashlib.sha256(content).hexdigest())
    try:
        df = read_table(content, filename)
    except Exception as e:  # malformed file
        res.errors.append(f"Could not read file: {e}")
        return res
    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = [c for c in OBSERVATION_REQUIRED if c not in df.columns]
    if missing:
        res.errors.append(f"Missing required columns: {', '.join(missing)}")
        return res
    for i, row in df.iterrows():
        rec = {c: (None if c not in df.columns or pd.isna(row.get(c)) else row.get(c))
               for c in OBSERVATION_REQUIRED + OBSERVATION_OPTIONAL}
        try:
            rec["value"] = float(rec["value"])
            rec["observation_date"] = pd.to_datetime(rec["observation_date"]).date()
        except (TypeError, ValueError):
            res.errors.append(f"Row {i + 2}: invalid value or observation_date – skipped")
            continue
        for dcol in ("publication_date", "period_start", "period_end"):
            if rec.get(dcol) is not None:
                rec[dcol] = pd.to_datetime(rec[dcol]).date()
        rec["includes_country_risk"] = _bool(row.get("includes_country_risk"))
        rec["is_synthetic"] = bool(_bool(row.get("is_synthetic")))
        rec["validation_status"] = "source_recorded" if rec.get("source_name") else "source_missing"
        if not rec.get("source_name"):
            res.warnings.append(f"Row {i + 2}: no source – observation cannot be approved until a source is added")
        rec["raw_file_hash"] = res.file_hash
        res.records.append(rec)
    return res


DATE_COLUMNS = ["date", "obs_date", "trade date", "index date", "as on date", "year"]
VALUE_COLUMNS = ["value", "total returns index", "total return index", "tri", "close", "close price",
                 "closing index value", "closing price", "closing value", "level", "price", "yield", "ytm",
                 "par yield", "return", "total_return"]


def _norm_header(c) -> str:
    return " ".join(str(c).replace("*", " ").replace("_", " ").strip().lower().split()).rstrip(".")


def series_columns(df: pd.DataFrame) -> tuple[str | None, list[str]]:
    """Detect the date column and the candidate value columns (official exports included)."""
    norm = {c: _norm_header(c) for c in df.columns}
    date_col = next((c for c in df.columns if norm[c] in DATE_COLUMNS), None)
    ranked = sorted((c for c in df.columns if norm[c] in VALUE_COLUMNS or norm[c].replace(" ", "_") in VALUE_COLUMNS),
                    key=lambda c: VALUE_COLUMNS.index(norm[c]) if norm[c] in VALUE_COLUMNS else 99)
    return date_col, ranked


def parse_dates(col: pd.Series) -> pd.Series:
    """ISO dates (YYYY-MM-DD) parsed as ISO; everything else day-first (31-03-2025, 31 Mar 2025)."""
    if pd.api.types.is_datetime64_any_dtype(col):
        return pd.to_datetime(col)
    s = col.astype(str).str.strip()
    iso = s.str.match(r"^\d{4}-\d{2}-\d{2}")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    if iso.any():
        out[iso] = pd.to_datetime(s[iso].str[:10], format="%Y-%m-%d", errors="coerce")
    if (~iso).any():
        out[~iso] = pd.to_datetime(s[~iso], errors="coerce", dayfirst=True, format="mixed")
    return out


def import_series(content: bytes, filename: str, value_column: str | None = None) -> tuple[pd.Series | None, ImportResult]:
    """Date + value series. Accepts generic files and official manual-download exports
    (e.g. Nifty Indices 'Date, Open, High, Low, Close' / 'Total Returns Index', NSE/BSE price history,
    FBIL/RBI yield tables): headers are normalised, thousand separators removed, dates read day-first."""
    res = ImportResult(file_hash=hashlib.sha256(content).hexdigest())
    try:
        df = read_table(content, filename)
    except Exception as e:
        res.errors.append(f"Could not read file: {e}")
        return None, res
    date_col, candidates = series_columns(df)
    val_col = value_column if value_column in df.columns else (candidates[0] if candidates else None)
    if not date_col or not val_col:
        res.errors.append("Series file needs a date column (Date / Year) and a value column "
                          "(Close / Total Returns Index / Value / Yield / Return)")
        return None, res
    res.warnings.append(f"Columns used: date = '{str(date_col).strip()}', value = '{str(val_col).strip()}'")
    if _norm_header(date_col) == "year":
        idx = pd.to_datetime(pd.to_numeric(df[date_col], errors="coerce").astype("Int64").astype(str) + "-12-31",
                             errors="coerce")
    else:
        idx = parse_dates(df[date_col])
    vals = pd.to_numeric(df[val_col].astype(str).str.replace(",", "").str.strip(), errors="coerce")
    bad = idx.isna() | vals.isna()
    if bad.any():
        res.warnings.append(f"{int(bad.sum())} row(s) with invalid date/value excluded (not filled)")
    s = pd.Series(vals[~bad].to_numpy(), index=idx[~bad]).sort_index()
    dups = s.index.duplicated()
    if dups.any():
        res.warnings.append(f"{int(dups.sum())} duplicate date(s) – last value kept")
        s = s[~s.index.duplicated(keep="last")]
    return s, res


def import_peers(content: bytes, filename: str) -> ImportResult:
    res = ImportResult(file_hash=hashlib.sha256(content).hexdigest())
    try:
        df = read_table(content, filename)
    except Exception as e:
        res.errors.append(f"Could not read file: {e}")
        return res
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "name" not in df.columns:
        res.errors.append("Peer file needs at least a 'name' column")
        return res
    for i, row in df.iterrows():
        rec = {c: (None if c not in df.columns or pd.isna(row.get(c)) else row.get(c)) for c in PEER_COLUMNS}
        for c in ("levered_beta", "market_cap", "debt", "cash", "tax_rate", "revenue", "ebitda", "pat"):
            if rec[c] is not None:
                rec[c] = float(rec[c])
        if rec["observation_date"] is not None:
            rec["observation_date"] = pd.to_datetime(rec["observation_date"]).date()
        rec["included"] = _bool(row.get("included")) is not False
        rec["is_synthetic"] = bool(_bool(row.get("is_synthetic")))
        if not rec.get("source"):
            res.warnings.append(f"Row {i + 2} ({rec['name']}): no source recorded")
        res.records.append(rec)
    return res
