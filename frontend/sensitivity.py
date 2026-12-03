import pandas as pd
import streamlit as st

from frontend import common
from services import valuation

s = common.session()
a, c = common.require_assignment(s)
m = valuation.build_model(s, a.id, include_sensitivity=True)
sens = m["sensitivity"]
if not sens:
    st.info("Sensitivity needs a valid FCFF DCF (forecast, WACC and terminal growth).")
    common.show_exceptions(m["exceptions"], ["DCF", "WACC", "Forecast"])
    st.stop()
st.caption(f"{sens['measure']} ({a.currency}). Base case is the centre cell. Recalculated live from approved inputs.")

for key, fr, fc in (("wacc_vs_growth", common.pct, common.pct), ("beta_vs_erp", lambda v: f"{v:.2f}", common.pct),
                    ("growth_vs_margin", lambda v: f"{v * 100:+.0f} pts", lambda v: f"{v * 100:+.0f} pts")):
    g = sens[key]
    df = pd.DataFrame(g["values"], index=[fr(r) for r in g["rows"]], columns=[fc(x) for x in g["cols"]])
    st.subheader(f"{g['row_label']} vs {g['col_label']}")
    st.dataframe(df.style.background_gradient(cmap="RdYlGn", axis=None),
                 column_config={col: st.column_config.NumberColumn(format="%.2f") for col in df.columns},
                 alt=f"Value per share sensitivity: {g['row_label']} by {g['col_label']}")
st.caption("Cells where terminal growth ≥ discount rate are blank (mathematically invalid).")
