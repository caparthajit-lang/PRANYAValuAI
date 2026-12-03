# Database migrations

Schema version 1 is created by `database.db.init_db()` from `database/models.py`, and the
version is recorded in the `schema_version` table.

For later versions, add numbered SQL or Python scripts here (`002_<change>.py`) and apply
them in `init_db()` when `schema_version` is lower than the script number. Moving to
PostgreSQL only needs `PRANYA_DB_URL` changed. Every model uses portable SQLAlchemy types.
