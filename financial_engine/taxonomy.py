"""Canonical chart of accounts used to map extracted line items."""
from __future__ import annotations

import difflib
import re

# key -> (label, statement, kind) ; kind: "item" or "total"
CANONICAL_ITEMS: dict[str, tuple[str, str, str]] = {
    # Statement of profit and loss
    "revenue": ("Revenue from operations", "PL", "item"),
    "other_income": ("Other income", "PL", "item"),
    "cost_of_materials": ("Cost of materials consumed", "PL", "item"),
    "employee_expenses": ("Employee benefits expense", "PL", "item"),
    "other_expenses": ("Other expenses", "PL", "item"),
    "depreciation": ("Depreciation and amortisation expense", "PL", "item"),
    "finance_costs": ("Finance costs", "PL", "item"),
    "exceptional_items": ("Exceptional items (income +ve / expense -ve)", "PL", "item"),
    "pbt": ("Profit before tax", "PL", "total"),
    "tax_expense": ("Tax expense", "PL", "item"),
    "pat": ("Profit for the year", "PL", "total"),
    # Balance sheet – equity and liabilities
    "share_capital": ("Equity share capital", "BS", "item"),
    "other_equity": ("Other equity", "BS", "item"),
    "long_term_borrowings": ("Long-term borrowings", "BS", "item"),
    "short_term_borrowings": ("Short-term borrowings", "BS", "item"),
    "trade_payables": ("Trade payables", "BS", "item"),
    "other_current_liabilities": ("Other current liabilities", "BS", "item"),
    "provisions": ("Provisions", "BS", "item"),
    "total_equity_liabilities": ("Total equity and liabilities", "BS", "total"),
    # Balance sheet – assets
    "ppe": ("Property, plant and equipment (net)", "BS", "item"),
    "cwip": ("Capital work-in-progress", "BS", "item"),
    "intangible_assets": ("Intangible assets", "BS", "item"),
    "non_current_investments": ("Non-current investments", "BS", "item"),
    "inventories": ("Inventories", "BS", "item"),
    "trade_receivables": ("Trade receivables", "BS", "item"),
    "cash_equivalents": ("Cash and cash equivalents", "BS", "item"),
    "other_current_assets": ("Other current assets", "BS", "item"),
    "total_assets": ("Total assets", "BS", "total"),
    # Cash flow statement
    "cfo": ("Net cash from operating activities", "CF", "total"),
    "capex": ("Purchase of property, plant and equipment", "CF", "item"),
    "cfi": ("Net cash used in investing activities", "CF", "total"),
    "cff": ("Net cash from financing activities", "CF", "total"),
}

ASSET_ITEMS = ["ppe", "cwip", "intangible_assets", "non_current_investments", "inventories",
               "trade_receivables", "cash_equivalents", "other_current_assets"]
EQUITY_LIABILITY_ITEMS = ["share_capital", "other_equity", "long_term_borrowings", "short_term_borrowings",
                          "trade_payables", "other_current_liabilities", "provisions"]

SYNONYMS: dict[str, list[str]] = {
    "revenue": ["revenue from operations", "revenue", "sales", "net sales", "turnover", "income from operations"],
    "other_income": ["other income", "non operating income"],
    "cost_of_materials": ["cost of materials consumed", "cost of goods sold", "material cost", "cogs",
                          "raw material consumed", "purchases and change in inventories"],
    "employee_expenses": ["employee benefits expense", "employee benefit expenses", "staff cost",
                          "salaries and wages", "employee cost"],
    "other_expenses": ["other expenses", "other operating expenses", "administrative expenses"],
    "depreciation": ["depreciation and amortisation expense", "depreciation and amortization expense",
                     "depreciation", "depreciation and amortisation"],
    "finance_costs": ["finance costs", "finance cost", "interest expense", "interest and finance charges"],
    "exceptional_items": ["exceptional items", "exceptional item", "exceptional income"],
    "pbt": ["profit before tax", "profit before taxation", "pbt"],
    "tax_expense": ["tax expense", "total tax expense", "income tax expense", "provision for tax"],
    "pat": ["profit for the year", "profit after tax", "net profit", "pat", "profit for the period"],
    "share_capital": ["equity share capital", "share capital"],
    "other_equity": ["other equity", "reserves and surplus", "reserves & surplus"],
    "long_term_borrowings": ["long term borrowings", "non current borrowings", "term loans"],
    "short_term_borrowings": ["short term borrowings", "current borrowings", "working capital loans"],
    "trade_payables": ["trade payables", "sundry creditors", "creditors"],
    "other_current_liabilities": ["other current liabilities", "other financial liabilities"],
    "provisions": ["provisions", "short term provisions", "long term provisions"],
    "total_equity_liabilities": ["total equity and liabilities", "total liabilities and equity",
                                 "total equity & liabilities"],
    "ppe": ["property plant and equipment", "property plant and equipment net", "fixed assets",
            "tangible assets", "net block"],
    "cwip": ["capital work in progress", "cwip"],
    "intangible_assets": ["intangible assets", "other intangible assets"],
    "non_current_investments": ["non current investments", "investments", "long term investments"],
    "inventories": ["inventories", "inventory", "stock in trade"],
    "trade_receivables": ["trade receivables", "sundry debtors", "debtors", "accounts receivable"],
    "cash_equivalents": ["cash and cash equivalents", "cash and bank balances", "cash & bank"],
    "other_current_assets": ["other current assets", "loans and advances", "other financial assets"],
    "total_assets": ["total assets"],
    "cfo": ["net cash from operating activities", "net cash generated from operating activities",
            "cash flow from operating activities"],
    "capex": ["purchase of property plant and equipment", "capital expenditure", "purchase of fixed assets"],
    "cfi": ["net cash used in investing activities", "net cash from investing activities"],
    "cff": ["net cash from financing activities", "net cash used in financing activities"],
}


def label_of(key: str) -> str:
    return CANONICAL_ITEMS.get(key, (key, "", ""))[0]


def normalise_label(label: str) -> str:
    s = label.lower().replace("&", " and ")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z ]", " ", s)
    s = re.sub(r"^\s*(note\s*)?[ivx]+\s+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def map_label(label: str, user_mappings: dict[str, str] | None = None) -> tuple[str | None, float]:
    """Map an original label to a canonical key. Returns (key, confidence)."""
    if user_mappings and label in user_mappings:
        return user_mappings[label], 1.0
    norm = normalise_label(label)
    if not norm:
        return None, 0.0
    for key, syns in SYNONYMS.items():
        if norm in syns:
            return key, 0.98
    best_key, best_score = None, 0.0
    for key, syns in SYNONYMS.items():
        for syn in syns:
            score = difflib.SequenceMatcher(None, norm, syn).ratio()
            if score > best_score:
                best_key, best_score = key, score
    if best_score >= 0.86:
        return best_key, round(best_score * 0.9, 2)
    return None, round(best_score * 0.5, 2)
