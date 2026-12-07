import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("VERMOEGEN_DATEN", str(tmp_path))
    from app import create_app
    return create_app({"TESTING": True, "DB_PFAD": str(tmp_path / "test.db"), "ERLAUBTE_IP": ""})


BENUTZER = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
ANDERER = "ffffeeeeddddccccbbbbaaaa99998888"


def _client(app, benutzer, name="Test", admin=False):
    c = app.test_client()
    c.csrf = app.config["CSRF"]
    c.environ_base["HTTP_X_REMOTE_USER_ID"] = benutzer
    c.environ_base["HTTP_X_REMOTE_USER_DISPLAY_NAME"] = name
    if admin:
        c.environ_base["HTTP_X_REMOTE_USER_GROUPS"] = "system-admin,system-users"
    return c


@pytest.fixture
def client(app):
    return _client(app, BENUTZER, "Test", admin=True)


@pytest.fixture
def anderer(app):
    """Zweiter HA-Benutzer ohne Adminrechte."""
    return _client(app, ANDERER, "Andere")


@pytest.fixture
def con(app):
    from app import db
    c = db.verbinden(app.config["DB_PFAD"])
    yield c
    c.close()
