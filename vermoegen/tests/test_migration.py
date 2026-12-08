import sqlite3

from app import db


def test_migration_von_version_1(tmp_path):
    pfad = tmp_path / "alt.db"
    alt = sqlite3.connect(pfad)
    alt.executescript("""
        CREATE TABLE wertpapier (id INTEGER PRIMARY KEY, name TEXT NOT NULL, isin TEXT NOT NULL UNIQUE,
            wkn TEXT NOT NULL DEFAULT '', art TEXT NOT NULL DEFAULT 'etf', symbol TEXT NOT NULL DEFAULT '',
            letzter_abruf_fehler TEXT NOT NULL DEFAULT '');
        CREATE TABLE einstellung (schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL);
        INSERT INTO einstellung VALUES ('schema', '1');
        INSERT INTO wertpapier (name, isin) VALUES ('X', 'IE00B4L5Y983');
    """)
    alt.commit()
    alt.close()
    con = db.verbinden(pfad)
    db.einrichten(con)
    assert con.execute("SELECT letzter_abruf FROM wertpapier").fetchone()[0] == ""
    assert con.execute("SELECT angelegt_von FROM wertpapier").fetchone()[0] == ""
    assert con.execute("SELECT wert FROM einstellung WHERE schluessel = 'schema'").fetchone()[0] == str(db.SCHEMA_VERSION)
    db.einrichten(con)  # zweiter Start ändert nichts


def test_migration_von_version_2_altdaten_ohne_benutzer(tmp_path):
    pfad = tmp_path / "v2.db"
    alt = sqlite3.connect(pfad)
    alt.executescript("""
        CREATE TABLE konto (id INTEGER PRIMARY KEY, name TEXT NOT NULL, art TEXT NOT NULL DEFAULT 'giro',
            institut TEXT NOT NULL DEFAULT '', iban TEXT NOT NULL DEFAULT '', anfangsdatum TEXT NOT NULL,
            anfangssaldo TEXT NOT NULL DEFAULT '0', notiz TEXT NOT NULL DEFAULT '', aktiv INTEGER NOT NULL DEFAULT 1,
            csv_vorlage TEXT NOT NULL DEFAULT '');
        CREATE TABLE einstellung (schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL);
        INSERT INTO einstellung VALUES ('schema', '2');
        INSERT INTO konto (name, anfangsdatum) VALUES ('Alt', '2024-01-01');
    """)
    alt.commit()
    alt.close()
    con = db.verbinden(pfad)
    db.einrichten(con)
    assert con.execute("SELECT benutzer FROM konto").fetchone()[0] == ""
    assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'wiederkehrend'").fetchone()
    assert con.execute("SELECT 1 FROM sqlite_master WHERE name = 'konto_benutzer'").fetchone()
