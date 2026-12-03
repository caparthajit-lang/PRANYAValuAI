import json

import pandas as pd
import streamlit as st

from ai_engine import rag, review
from ai_engine.prompts import PROMPTS
from ai_engine.providers import ProviderError, get_provider
from frontend import common
from services import market, reporting, valuation
from services.core import get_setting

s = common.session()
u = common.user(s)
a, c = common.require_assignment(s)
m = valuation.build_model(s, a.id, include_sensitivity=False)

t_ex, t_rules, t_search, t_ai = st.tabs(["Exception list", "Rule-based reviews", "Document search (RAG)",
                                         "AI drafting (optional)"])
with t_ex:
    st.caption("Deterministic consistency review (Prompts F & G logic): data gaps, unapproved inputs, valuation-date "
               "integrity, currency, capital structure, premium duplication, terminal value and reconciliation.")
    ex = pd.DataFrame(m["exceptions"])
    if ex.empty:
        st.success("No exceptions.")
    else:
        st.dataframe(ex, hide_index=True, alt="Exceptions by severity and area")
    st.markdown("**Approval checklist**")
    st.dataframe(pd.DataFrame(valuation.approval_checklist(s, a.id, m)), hide_index=True,
                 alt="Readiness checklist for report issue")

with t_rules:
    st.markdown("**Forecast review (Prompt C – rule-based)**")
    st.dataframe(pd.DataFrame(review.forecast_review(m)), hide_index=True, alt="Forecast review findings")
    st.markdown("**Peer review (Prompt E – rule-based)**")
    st.dataframe(pd.DataFrame(review.peer_review(market.peers_frame(s, a.id))), hide_index=True,
                 alt="Peer group review questions")
    st.markdown("**Executive summary draft (Prompt I – deterministic template from approved numbers)**")
    draft = review.template_executive_summary(valuation.snapshot(m))
    st.text_area("Draft", draft, height=160, key="exec_draft")
    if st.button("Save as executive commentary (draft narrative)"):
        common.act(s, lambda: reporting.save_narrative(s, u, a.id, "executive_commentary", draft, "system_template"),
                   "Saved as draft")

with t_search:
    q = st.text_input("Ask about the uploaded documents", placeholder="e.g. exceptional items, borrowings, audited")
    if q:
        hits = rag.search(s, a.id, q)
        if not hits:
            st.info("No matching passages.")
        for h in hits:
            with st.container(border=True):
                st.markdown(f"**{h['document']}** · {h['reference']} · score {h['score']:.2f}")
                st.text(h["text"])

with t_ai:
    prov = get_provider()
    ok, msg = prov.available()
    allowed = get_setting(s, "allow_external_ai", "false") == "true"
    st.markdown(f"Provider: **{msg}** · external processing authorised: **{'yes' if allowed else 'no'}**")
    if not ok or not allowed:
        st.info("AI drafting is optional. Configure a provider in `.env` and authorise external processing in "
                "Settings. All valuation calculations work without AI.")
    else:
        code = st.selectbox("Prompt", list(PROMPTS), format_func=lambda k: f"{k} – {PROMPTS[k][1]}")
        snap = valuation.snapshot(m)
        payload = {"company": snap["company"]["name"], "valuation_date": snap["assignment"]["valuation_date"],
                   "summary": valuation.model_summary(m), "parameters": snap["parameters"],
                   "exceptions": snap["exceptions"], "forecast": (snap.get("forecast") or {}).get("drivers")}
        st.caption("Only the approved dataset below is sent. Review it before sending.")
        st.json(payload, expanded=False)
        keys = {"C": ["findings"], "F": ["exceptions"], "G": ["findings"], "H": ["section", "text"],
                "I": ["text"]}.get(code, [])
        if st.button("Send to AI provider", type="primary"):
            try:
                res = review.run_prompt(code, payload, keys)
                st.warning(res.label, icon=":material/smart_toy:")
                st.json(res.data)
                text = res.data.get("text")
                if text:
                    extra = review.numbers_preserved(json.dumps(payload, default=str), text)
                    if extra:
                        st.error(f"Numbers not found in source data: {extra[:10]} – verify before use.")
                    if st.button("Save text as draft narrative"):
                        common.act(s, lambda: reporting.save_narrative(s, u, a.id, res.data.get("section",
                                   "executive_commentary"), text, "ai_draft"), "Saved as AI draft")
            except ProviderError as e:
                st.error(f"AI provider unavailable: {e}. Deterministic features are unaffected.")
