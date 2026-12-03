"""Desktop launcher: runs the same Streamlit app locally and opens it in the default browser.

Shares the application services and SQLite database with the web launcher. Used by run_desktop.bat
and as the PyInstaller entry point for the Windows EXE.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path


def _free_port(preferred: int = 8501) -> int:
    for port in range(preferred, preferred + 50):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return preferred


def main() -> None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    os.chdir(base)
    sys.path.insert(0, str(base))
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    if os.getenv("PRANYA_NO_BROWSER", "").lower() not in ("1", "true", "yes"):
        threading.Timer(3.0, lambda: webbrowser.open(url)).start()
    print(f"PRANYAValuAI running at {url}  (close this window to stop)")
    from streamlit.web import cli as stcli

    sys.argv = ["streamlit", "run", str(base / "app.py"), "--server.headless=true",
                "--server.address=127.0.0.1", f"--server.port={port}", "--global.developmentMode=false",
                "--browser.gatherUsageStats=false"]
    if os.getenv("PRANYA_AGENT_API", "").lower() in ("1", "true", "yes"):  # verification/testing only
        sys.argv.append("--server.enableAgentApi=true")
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
