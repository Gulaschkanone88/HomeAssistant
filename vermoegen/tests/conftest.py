import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("VERMOEGEN_DATEN", str(tmp_path))
    from app import create_app
    return create_app({"TESTING": True, "DB_PFAD": str(tmp_path / "test.db"), "ERLAUBTE_IP": ""})


@pytest.fixture
def client(app):
    c = app.test_client()
    c.csrf = app.config["CSRF"]
    return c


@pytest.fixture
def con(app):
    from app import db
    c = db.verbinden(app.config["DB_PFAD"])
    yield c
    c.close()
