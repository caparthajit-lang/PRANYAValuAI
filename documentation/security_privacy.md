# Security, privacy and data handling

* **Secrets**: these are read only from environment variables or `.env`. `.env` is git-ignored, and `.env.example`
  contains placeholders only. Keys are never stored in the database, logged or displayed.
* **Uploads**: only `.pdf`, `.xlsx`, `.xls`, `.csv` and `.docx` are allowed, up to 25 MB by default. The file
  signature must match the extension (`%PDF-`, ZIP `PK`, OLE header), CSV must be valid UTF-8, path traversal is
  rejected and names are sanitised. Files are stored under `data/uploads/<assignment>/` with a hash prefix, and
  duplicates are detected by SHA-256.
* **Malformed files**: parser and import errors are caught and reported, and the app keeps running.
* **AI**: off by default. External processing needs explicit authorisation, and source documents are never sent.
* **Market data**: only authorised or licensed endpoints are used, and the source register records licence notes.
* **Access control**: the capstone runs in single-workstation mode with preparer, reviewer and admin roles. Approvals
  and issue need the reviewer or admin role. This is not authentication; the commercial roadmap covers SSO and RBAC.
* **Audit**: changes, overrides and approvals are logged with actor, timestamp, old and new values, and reason.
* **Repository hygiene**: `data/`, `.venv/`, `dist/`, `build/` and `*.db` are git-ignored. Use only fictitious or
  properly anonymised data in public repositories.

## Backup and restore
**Settings → Create database backup** copies the SQLite file to `data/backup_<timestamp>.db`. To restore, close the
app, replace `data/pranyavaluai.db` with the backup, and restart. Back up `data/uploads` and `data/outputs` along with it.

## Compliance statements
The application does not claim compliance with any law, valuation standard or ICAI requirement. The framework is
recorded per assignment and must be confirmed by the valuer.
