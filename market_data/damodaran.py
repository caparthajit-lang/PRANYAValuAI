"""Parsers for Prof. A. Damodaran's published datasets (NYU Stern).

The datasets are published for public download at
https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html (current) and
dataarchived.html (dated vintages). The same parsers handle files fetched by the connector and
copies a user downloaded manually. Parsers locate rows and columns by their labels, not fixed
positions, and fail loudly if the expected labels are missing. They never guess a value.

Layouts handled (verified against files dated Jan-2026; older vintages share the labels):
* ctryprem*.xls(x)  – sheet "ERPs by country": "Date of update:", header row starting "Country",
                       columns "Total Equity Risk Premium" and "Country Risk Premium".
* histretSP*.xls(x) – sheet "Returns by year": header row starting "Year", columns
                       "S&P 500 (includes dividends)", "3-month T.Bill", "US T. Bond".
* beta<Region>.xls  – sheet "Industry Averages": "Date updated:", header row "Industry Name".
"""
from __future__ import annotations

import io
import re
import warnings
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

LICENCE_NOTE = ("Public dataset by Prof. A. Damodaran (NYU Stern). Cite the source and dataset date; "
                "check the site's usage terms before redistribution.")


class DamodaranParseError(ValueError):
    pass


@dataclass
class ParsedDataset:
    kind: str  # country_risk | historical_returns | industry_betas
    publication_date: date | None
    records: list[dict] = field(default_factory=list)  # observation records
    series: dict[str, pd.Series] = field(default_factory=dict)  # annual series (year-indexed)
    notes: list[str] = field(default_factory=list)


def _book(content: bytes) -> pd.ExcelFile:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pd.ExcelFile(io.BytesIO(content), engine="calamine")


def _sheet(xl: pd.ExcelFile, wanted: str) -> pd.DataFrame:
    name = next((s for s in xl.sheet_names if s.strip().lower() == wanted.lower()), None)
    if name is None:
        name = next((s for s in xl.sheet_names if wanted.lower() in s.lower()), None)
    if name is None:
        raise DamodaranParseError(f"Sheet '{wanted}' not found (sheets: {xl.sheet_names})")
    return pd.read_excel(xl, name, header=None)


def _label_value(df: pd.DataFrame, label: str, rows: int = 15):
    for i in range(min(rows, len(df))):
        if str(df.iat[i, 0]).strip().lower().startswith(label.lower()):
            return df.iat[i, 1]
    return None


def _as_date(v) -> date | None:
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.date() if isinstance(v, datetime) else v.to_pydatetime().date()
    if isinstance(v, date):
        return v
    try:
        return pd.to_datetime(str(v), dayfirst=False).date()
    except (ValueError, TypeError):
        return None


def _header_row(df: pd.DataFrame, first_cell: str, rows: int = 40) -> int:
    for i in range(min(rows, len(df))):
        if str(df.iat[i, 0]).strip().lower() == first_cell.lower():
            return i
    raise DamodaranParseError(f"Header row starting '{first_cell}' not found")


def _col(header: list[str], *needles: str) -> int:
    for needle in needles:
        for j, h in enumerate(header):
            if needle.lower() in str(h).strip().lower():
                return j
    raise DamodaranParseError(f"Column {needles} not found in header {header}")


def _num(v) -> float | None:
    try:
        f = float(v)
        return None if pd.isna(f) else f
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- country risk / ERP
def parse_country_risk(content: bytes, country: str = "India") -> ParsedDataset:
    df = _sheet(_book(content), "ERPs by country")
    pub = _as_date(_label_value(df, "Date of update"))
    h = _header_row(df, "Country")
    header = [str(x) for x in df.iloc[h].tolist()]
    c_erp = _col(header, "Total Equity Risk Premium")
    c_crp = _col(header, "Country Risk Premium")
    rows = df.index[df.iloc[:, 0].astype(str).str.strip().str.lower() == country.strip().lower()]
    rows = [r for r in rows if r > h]
    if not rows:
        raise DamodaranParseError(f"Country '{country}' not found in 'ERPs by country'")
    r = rows[0]
    total, crp = _num(df.iat[r, c_erp]), _num(df.iat[r, c_crp])
    if total is None or crp is None:
        raise DamodaranParseError(f"ERP/CRP values for {country} are blank")
    rating = str(df.iat[r, 2]) if df.shape[1] > 2 else ""
    out = ParsedDataset("country_risk", pub)
    base = {"currency": "USD", "market": country, "observation_date": pub, "publication_date": pub,
            "period_start": None, "period_end": None}
    out.records = [
        {**base, "parameter": "erp", "value": total, "unit": "decimal", "includes_country_risk": True,
         "methodology": f"Damodaran total ERP for {country} = mature-market ERP + CRP (rating {rating}); "
                        "USD-based – confirm currency/inflation treatment"},
        {**base, "parameter": "country_risk_premium", "value": crp, "unit": "decimal",
         "methodology": f"Damodaran rating-based CRP for {country} (default spread × relative equity volatility)"},
        {**base, "parameter": "erp", "value": total - crp, "unit": "decimal", "includes_country_risk": False,
         "market": "Mature market",
         "methodology": "Damodaran mature-market ERP (implied ERP for the S&P 500 basis); excludes country risk"},
    ]
    if pub is None:
        out.notes.append("'Date of update' not found – publication date must be confirmed manually")
    return out


# --------------------------------------------------------------------------- historical returns
def parse_historical_returns(content: bytes) -> ParsedDataset:
    df = _sheet(_book(content), "Returns by year")
    h = _header_row(df, "Year")
    header = [str(x) for x in df.iloc[h].tolist()]
    cols = {"sp500_total_return": _col(header, "S&P 500"),
            "tbill_3m_return": _col(header, "3-month T.Bill", "T.Bill"),
            "tbond_10y_return": _col(header, "US T. Bond", "T. Bond")}
    body = df.iloc[h + 1:]
    years = pd.to_numeric(body.iloc[:, 0], errors="coerce")
    keep = years.notna() & (years >= 1900) & (years <= 2100)
    body, years = body[keep], years[keep].astype(int)
    out = ParsedDataset("historical_returns", None)
    for key, c in cols.items():
        s = pd.Series(pd.to_numeric(body.iloc[:, c], errors="coerce").to_numpy(), index=years.to_numpy()).dropna()
        out.series[key] = s
    last = int(years.max())
    out.publication_date = date(last + 1, 1, 1)
    out.notes.append(f"Annual US returns {int(years.min())}–{last} (USD). Publication date approximated as "
                     f"1-Jan-{last + 1} (dataset is updated each January); verify against the file.")
    return out


# --------------------------------------------------------------------------- industry betas
def region_from_filename(name: str) -> str:
    m = re.match(r"^beta(India|Global|emerg|Europe|China|Japan|Rest)", name or "", re.I)
    return {"emerg": "Emerging markets", "Rest": "Australia/NZ/Canada"}.get(m.group(1), m.group(1)) if m else "US"


def parse_industry_betas(content: bytes, region: str = "India") -> ParsedDataset:
    df = _sheet(_book(content), "Industry Averages")
    pub = _as_date(_label_value(df, "Date updated"))
    h = _header_row(df, "Industry Name")
    header = [str(x) for x in df.iloc[h].tolist()]
    c = {"n": _col(header, "Number of firms"), "beta": _col(header, "Beta"), "de": _col(header, "D/E"),
         "tax": _col(header, "Tax rate"), "bu": _col(header, "Unlevered beta")}
    try:
        c["bu_cash"] = _col(header, "corrected for cash")
    except DamodaranParseError:
        c["bu_cash"] = None
    out = ParsedDataset("industry_betas", pub)
    for i in range(h + 1, len(df)):
        name = str(df.iat[i, 0]).strip()
        bu = _num(df.iat[i, c["bu"]])
        if not name or name.lower() == "nan" or bu is None:
            continue
        lev, de, tax, n = (_num(df.iat[i, c[k]]) for k in ("beta", "de", "tax", "n"))
        cash = _num(df.iat[i, c["bu_cash"]]) if c["bu_cash"] is not None else None
        out.records.append({
            "parameter": "industry_unlevered_beta", "value": bu, "unit": "decimal", "instrument": name,
            "market": region, "currency": None, "observation_date": pub, "publication_date": pub,
            "methodology": (f"Damodaran {region} industry average: levered beta {lev:.4f}; D/E {de:.4f}; "
                            f"effective tax {tax:.4f}; firms {int(n) if n else 'n/a'}"
                            + (f"; cash-corrected unlevered {cash:.4f}" if cash is not None else ""))})
    if not out.records:
        raise DamodaranParseError("No industry rows parsed from 'Industry Averages'")
    return out


PARSERS = {"country_risk": parse_country_risk, "historical_returns": parse_historical_returns,
           "industry_betas": parse_industry_betas}
FILE_PATTERNS = {"country_risk": r"^ctryprem", "historical_returns": r"^histretSP",
                 "industry_betas": r"^(beta(India|Global|emerg|Europe|China|Japan|Rest)|betas)\.xlsx?$"}
# Note: archive file names carry the PRIOR year (e.g. ctryprem24.xlsx is dated 1-Jan-2025); the
# publication date is therefore always read from inside the workbook, never inferred from the name.
