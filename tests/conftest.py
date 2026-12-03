import os
import tempfile

import pytest

# isolate test data before any project module reads settings
_TMP = tempfile.mkdtemp(prefix="pranya_test_")
os.environ["PRANYA_DATA_DIR"] = _TMP
os.environ["PRANYA_DB_URL"] = f"sqlite:///{_TMP}/test.db"


@pytest.fixture()
def db_session():
    from database.db import session_factory
    from services.core import ensure_default_user

    s = session_factory()()
    ensure_default_user(s)
    s.commit()
    yield s
    s.rollback()
    s.close()


@pytest.fixture()
def fresh_db(tmp_path, monkeypatch):
    """A brand-new database per test."""
    from database import db
    from services.core import ensure_default_user

    url = f"sqlite:///{tmp_path.as_posix()}/t.db"
    s = db.session_factory(url)()
    ensure_default_user(s)
    s.commit()
    yield s
    s.close()
