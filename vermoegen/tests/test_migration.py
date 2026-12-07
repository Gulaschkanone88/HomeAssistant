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
    assert con.execute("SELECT wert FROM einstellung WHERE schluessel = 'schema'").fetchone()[0] == "2"
    db.einrichten(con)  # zweiter Start ändert nichts
