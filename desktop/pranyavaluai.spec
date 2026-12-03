# PyInstaller spec for the PRANYAValuAI desktop executable (one-folder build).
# Build with:  scripts\build_exe.bat
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "app.py"), "."),
    (str(ROOT / "frontend"), "frontend"),
    (str(ROOT / "sample_data"), "sample_data"),
    (str(ROOT / "ai_engine" / "prompts"), "ai_engine/prompts"),
    (str(ROOT / ".streamlit"), ".streamlit"),
]
datas += collect_data_files("streamlit")
datas += copy_metadata("streamlit")
for pkg in ("openpyxl", "docx", "reportlab", "matplotlib"):
    datas += collect_data_files(pkg)

hidden = []
for pkg in ("config", "database", "services", "financial_engine", "valuation_engine", "market_data",
            "document_engine", "report_engine", "ai_engine", "frontend"):
    hidden += collect_submodules(pkg)
hidden += collect_submodules("streamlit")
hidden += ["scipy.special._cdflib", "statsmodels", "pypdf", "sqlalchemy.dialects.sqlite", "python_calamine"]

a = Analysis([str(ROOT / "main.py")], pathex=[str(ROOT)], datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "PyQt5", "PySide6"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PRANYAValuAI", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="PRANYAValuAI")
