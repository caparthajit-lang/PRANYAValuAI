"""Headless UI smoke tests: every page renders without exceptions on the approved demo."""
import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["dashboard", "clients", "assignments", "documents", "mapping", "historical", "forecast", "market_data",
         "beta", "capm", "wacc", "valuation", "adjustments", "sensitivity", "ai_review", "reports", "audit",
         "settings_page"]


@pytest.fixture(scope="module")
def seeded():
    from database.db import session_factory
    from services import demo
    from services.core import current_user

    s = session_factory()()
    aid = demo.create_demo(s, current_user(s), auto_approve=True)
    s.commit()
    s.close()
    return aid


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(seeded, page):
    at = AppTest.from_file("../app.py", default_timeout=120).run()
    assert not at.exception
    at.switch_page(f"frontend/{page}.py").run()
    assert not at.exception, at.exception[0].message if at.exception else ""
