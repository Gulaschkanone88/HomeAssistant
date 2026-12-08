import json

from app import __version__, installieren


def test_installation_und_update(tmp_path):
    (tmp_path / "configuration.yaml").write_text("")
    assert installieren.installieren("geheim", "http://abc-vermoegen:8099", tmp_path) == "neu"
    ziel = tmp_path / "custom_components" / "vermoegen"
    assert (ziel / "llm_api.py").exists() and (ziel / "manifest.json").exists()
    verbindung = json.loads((ziel / "verbindung.json").read_text())
    assert verbindung == {"adresse": "http://abc-vermoegen:8099", "schluessel": "geheim"}
    assert oct((ziel / "verbindung.json").stat().st_mode)[-3:] == "600"
    assert installieren.installieren("geheim", "http://abc-vermoegen:8099", tmp_path) == "aktuell"
    manifest = json.loads((ziel / "manifest.json").read_text())
    manifest["version"] = "0.0.1"
    (ziel / "manifest.json").write_text(json.dumps(manifest))
    (ziel / "alt.py").write_text("")
    assert installieren.installieren("neu", "http://abc-vermoegen:8099", tmp_path) == "aktualisiert"
    assert not (ziel / "alt.py").exists()
    assert json.loads((ziel / "verbindung.json").read_text())["schluessel"] == "neu"


def test_ohne_ha_konfiguration(tmp_path, monkeypatch):
    monkeypatch.setenv("VERMOEGEN_HA_CONFIG", str(tmp_path / "fehlt"))
    assert installieren.installieren("x") == "kein_ziel"


def test_versionen_gleich():
    manifest = json.loads((installieren.QUELLE / "manifest.json").read_text())
    assert manifest["version"] == __version__
