"""Central configuration. Secrets come only from environment variables / .env."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

APP_NAME = "PRANYAValuAI"
APP_TITLE = "PRANYAValuAI – Company Valuation & Report Automation"
APP_VERSION = "2.0.0-capstone"

if getattr(sys, "frozen", False):  # PyInstaller bundle
    BASE_DIR = Path(getattr(sys, "_MEIPASS"))
    _default_data = Path(sys.executable).resolve().parent / "data"
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    _default_data = BASE_DIR / "data"

load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("PRANYA_DATA_DIR", str(_default_data)))
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "outputs"
CACHE_DIR = DATA_DIR / "cache"
LOG_DIR = DATA_DIR / "logs"
for _d in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR, CACHE_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DB_URL = os.getenv("PRANYA_DB_URL", f"sqlite:///{(DATA_DIR / 'pranyavaluai.db').as_posix()}")
SAMPLE_DATA_DIR = BASE_DIR / "sample_data"
TEMPLATE_DIR = BASE_DIR / "report_engine" / "templates"
PROMPT_DIR = BASE_DIR / "ai_engine" / "prompts"

MAX_UPLOAD_MB = int(os.getenv("PRANYA_MAX_UPLOAD_MB", "25"))
ALLOWED_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".csv", ".docx"}

# AI provider configuration (optional). The app is fully usable without AI.
AI_PROVIDER = os.getenv("PRANYA_AI_PROVIDER", "none").lower()  # none | openai | gemini
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "")
AI_TIMEOUT_SECONDS = int(os.getenv("PRANYA_AI_TIMEOUT", "60"))

# Market data connector configuration (all optional; manual import always available)
CONNECTOR_TIMEOUT_SECONDS = int(os.getenv("PRANYA_CONNECTOR_TIMEOUT", "20"))
CONNECTOR_CACHE_HOURS = int(os.getenv("PRANYA_CONNECTOR_CACHE_HOURS", "24"))

DISCLAIMER = (
    "PRANYAValuAI is a professional decision-support tool. All valuation conclusions, "
    "assumptions, report disclosures and final outputs remain subject to review and "
    "approval by a qualified professional. It does not replace the independent judgement, "
    "statutory responsibilities or sign-off of a registered valuer."
)

UNIT_FACTORS = {
    "units": 1.0,
    "thousands": 1e3,
    "lakhs": 1e5,
    "millions": 1e6,
    "crores": 1e7,
}
