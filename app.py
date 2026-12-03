"""PRANYAValuAI – Streamlit entry point (web app; also launched by the desktop launcher)."""
import streamlit as st

from config import settings
from frontend import common
from services.assignments import list_assignments
from services.core import ensure_default_user

st.set_page_config(page_title=settings.APP_NAME, page_icon=":material/account_balance:", layout="wide")

s = common.session()
ensure_default_user(s)
s.commit()


def P(path, title, icon, help_):
    return st.Page(f"frontend/{path}.py", title=title, icon=icon, help=help_)


page = st.navigation({
    "": [P("dashboard", "Dashboard", ":material/dashboard:",
           "Assignments, status, pending reviews, recent reports and key valuation metrics.")],
    "Engagement": [
        P("clients", "Clients & companies", ":material/domain:", "Client and company master data, share capital."),
        P("assignments", "Assignments", ":material/assignment:",
          "Create and edit valuation assignments: purpose, basis, valuation date, scope. Load the demo."),
        P("documents", "Document centre", ":material/upload_file:",
          "Upload, classify and parse source documents with provenance."),
        P("mapping", "Financial mapping", ":material/account_tree:",
          "Map extracted values to the standard taxonomy, reconcile and approve into the model."),
    ],
    "Analysis": [
        P("historical", "Historical analysis", ":material/query_stats:",
          "Trends, ratios, working capital and normalisation adjustments."),
        P("forecast", "Forecast model", ":material/trending_up:",
          "Editable drivers, base/upside/downside scenarios and forecast checks."),
        P("market_data", "MarketData hub", ":material/hub:",
          "Source catalogue, connector health, dated market data import and provenance."),
        P("beta", "Beta analysis", ":material/ssid_chart:",
          "Regression beta, bottom-up beta and professional override."),
        P("capm", "CAPM / ERP", ":material/functions:",
          "Risk-free rate, ERP, premiums, cost of equity and parameter approvals."),
        P("wacc", "WACC", ":material/percent:", "Cost of debt, tax, capital structure weights and WACC."),
    ],
    "Valuation": [
        P("valuation", "Valuation models", ":material/calculate:", "DCF (FCFF/FCFE), market multiples and NAV."),
        P("adjustments", "Adjustments & conclusion", ":material/tune:",
          "DLOC/DLOM assessment, method reconciliation and conclusion approval."),
        P("sensitivity", "Sensitivity", ":material/grid_on:", "WACC vs growth, beta vs ERP, growth vs margin."),
        P("ai_review", "AI review", ":material/smart_toy:",
          "Exceptions, data gaps, rule-based reviews, document search and optional AI drafts."),
        P("reports", "Report builder", ":material/description:",
          "Generate DOCX/PDF/XLSX, run QC, issue and reproduce snapshots."),
    ],
    "Control": [
        P("audit", "Audit trail", ":material/history:", "Who changed what, when, why and with what approval."),
        P("settings_page", "Settings", ":material/settings:",
          "User/role, AI provider, connectors, backups and data controls."),
    ],
})

with st.sidebar:
    st.markdown(f"**{settings.APP_NAME}** · v{settings.APP_VERSION}")
    rows = list_assignments(s)
    if rows:
        ids = [a.id for a, _ in rows]
        labels = {a.id: f"#{a.id} {c.name[:28]} ({a.valuation_date})" for a, c in rows}
        if st.session_state.get("pending_aid") in ids:
            st.session_state["aid"] = st.session_state.pop("pending_aid")
        if st.session_state.get("aid") not in ids:
            st.session_state["aid"] = ids[0]
        st.selectbox("Active assignment", ids, format_func=lambda i: labels[i], key="aid")
    else:
        st.caption("No assignments yet – create one or load the demo on the Assignments page.")
    u = common.user(s)
    st.caption(f"User: **{u.display_name}** ({u.role})")

st.title(page.title, icon=page.icon)
page.run()
