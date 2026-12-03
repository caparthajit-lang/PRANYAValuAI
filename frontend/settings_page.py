import shutil
from datetime import datetime

import streamlit as st
from sqlalchemy import select

from ai_engine.providers import get_provider
from config import settings
from database.models import User
from frontend import common
from services.core import get_setting, set_setting

s = common.session()
u = common.user(s)

st.subheader("User and role")
users = s.scalars(select(User).where(User.active)).all()
st.caption("Capstone single-workstation mode with role switching. Approvals require the reviewer or admin role; "
           "the commercial architecture would use authenticated, role-based access.")
names = [x.username for x in users]
pick = st.selectbox("Act as", names, index=names.index(u.username),
                    format_func=lambda n: next(f"{x.display_name} ({x.role})" for x in users if x.username == n))
if pick != u.username and st.button("Switch user"):
    common.act(s, lambda: set_setting(s, "current_user", pick, u.username), "User switched")
    st.rerun()

st.subheader("AI provider")
ok, msg = get_provider().available()
st.markdown(f"Configured provider: `{settings.AI_PROVIDER}` · {msg}")
st.caption("Keys are read only from environment variables / `.env` (see `.env.example`). They are never stored in "
           "the database or shown here.")
allowed = get_setting(s, "allow_external_ai", "false") == "true"
new_allowed = st.toggle("Authorise sending approved assignment data to the external AI provider", value=allowed,
                        help="Off by default. Confidential documents are never sent; only the dataset you review.")
if new_allowed != allowed:
    common.act(s, lambda: set_setting(s, "allow_external_ai", "true" if new_allowed else "false", u.username), "Saved")

st.subheader("Presentation")
dec = st.number_input("Report decimal places (presentation only)", 0, 4,
                      int(get_setting(s, "decimals", "2") or 2))
if st.button("Save presentation settings"):
    common.act(s, lambda: set_setting(s, "decimals", str(dec), u.username), "Saved")

st.subheader("Data, backup and restore")
st.markdown(f"Data folder: `{settings.DATA_DIR}`  \nDatabase: `{settings.DB_URL.split('///')[-1]}`")
db_path = settings.DB_URL.split("///")[-1]
if settings.DB_URL.startswith("sqlite") and st.button("Create database backup", icon=":material/backup:"):
    dst = settings.DATA_DIR / f"backup_{datetime.now():%Y%m%d_%H%M%S}.db"
    shutil.copy2(db_path, dst)
    st.success(f"Backup written to {dst}")
st.caption("Restore: close the app, replace pranyavaluai.db with a backup copy, restart. Uploaded files live in "
           "data/uploads and generated reports in data/outputs – back these up together.")
st.subheader("About")
st.markdown(f"{settings.APP_TITLE} · version {settings.APP_VERSION}")
common.disclaimer()
