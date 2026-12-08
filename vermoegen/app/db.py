"""SQLite-Datenbank unter /data (wird von Home-Assistant-Backups erfasst)."""

import os
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS konto (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    art TEXT NOT NULL DEFAULT 'giro',
    institut TEXT NOT NULL DEFAULT '',
    iban TEXT NOT NULL DEFAULT '',
    anfangssaldo TEXT NOT NULL DEFAULT '0',
    anfangsdatum TEXT NOT NULL,
    notiz TEXT NOT NULL DEFAULT '',
    aktiv INTEGER NOT NULL DEFAULT 1,
    csv_vorlage TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS umsatz (
    id INTEGER PRIMARY KEY,
    konto_id INTEGER NOT NULL REFERENCES konto(id) ON DELETE CASCADE,
    datum TEXT NOT NULL,
    betrag TEXT NOT NULL,
    text TEXT NOT NULL DEFAULT '',
    gegenpartei TEXT NOT NULL DEFAULT '',
    kategorie TEXT NOT NULL DEFAULT '',
    quelle TEXT NOT NULL DEFAULT 'manuell',
    hash TEXT,
    UNIQUE (konto_id, hash)
);
CREATE INDEX IF NOT EXISTS umsatz_konto_datum ON umsatz (konto_id, datum);

CREATE TABLE IF NOT EXISTS depot (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    institut TEXT NOT NULL DEFAULT '',
    notiz TEXT NOT NULL DEFAULT '',
    aktiv INTEGER NOT NULL DEFAULT 1,
    csv_vorlage TEXT NOT NULL DEFAULT '',
    depotnummer TEXT NOT NULL DEFAULT '',
    konto_id INTEGER REFERENCES konto(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS wertpapier (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    isin TEXT NOT NULL UNIQUE,
    wkn TEXT NOT NULL DEFAULT '',
    art TEXT NOT NULL DEFAULT 'etf',
    symbol TEXT NOT NULL DEFAULT '',
    letzter_abruf_fehler TEXT NOT NULL DEFAULT '',
    letzter_abruf TEXT NOT NULL DEFAULT '',
    angelegt_von TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS transaktion (
    id INTEGER PRIMARY KEY,
    depot_id INTEGER NOT NULL REFERENCES depot(id) ON DELETE CASCADE,
    wertpapier_id INTEGER NOT NULL REFERENCES wertpapier(id),
    datum TEXT NOT NULL,
    art TEXT NOT NULL,
    stueck TEXT NOT NULL DEFAULT '0',
    kurs TEXT NOT NULL DEFAULT '0',
    betrag TEXT NOT NULL DEFAULT '0',
    gebuehren TEXT NOT NULL DEFAULT '0',
    steuern TEXT NOT NULL DEFAULT '0',
    notiz TEXT NOT NULL DEFAULT '',
    quelle TEXT NOT NULL DEFAULT 'manuell',
    hash TEXT,
    UNIQUE (depot_id, hash)
);
CREATE INDEX IF NOT EXISTS transaktion_depot ON transaktion (depot_id, wertpapier_id, datum);
CREATE TABLE IF NOT EXISTS kurs (
    wertpapier_id INTEGER NOT NULL REFERENCES wertpapier(id) ON DELETE CASCADE,
    datum TEXT NOT NULL,
    kurs TEXT NOT NULL,
    quelle TEXT NOT NULL DEFAULT 'manuell',
    PRIMARY KEY (wertpapier_id, datum)
);

CREATE TABLE IF NOT EXISTS sachwert (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    kategorie TEXT NOT NULL DEFAULT 'sonstiges',
    notiz TEXT NOT NULL DEFAULT '',
    aktiv INTEGER NOT NULL DEFAULT 1,
    anschaffung_datum TEXT NOT NULL DEFAULT '',
    anschaffung_preis TEXT NOT NULL DEFAULT '',
    nutzung TEXT NOT NULL DEFAULT '',
    adresse TEXT NOT NULL DEFAULT '',
    grundbuch TEXT NOT NULL DEFAULT '',
    abteilung2 TEXT NOT NULL DEFAULT '',
    abteilung3 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS bewertung (
    id INTEGER PRIMARY KEY,
    sachwert_id INTEGER NOT NULL REFERENCES sachwert(id) ON DELETE CASCADE,
    datum TEXT NOT NULL,
    wert TEXT NOT NULL,
    notiz TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS schuld (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    glaeubiger TEXT NOT NULL DEFAULT '',
    ursprungsbetrag TEXT NOT NULL DEFAULT '0',
    zinssatz TEXT NOT NULL DEFAULT '',
    rate TEXT NOT NULL DEFAULT '',
    beginn TEXT NOT NULL,
    notiz TEXT NOT NULL DEFAULT '',
    aktiv INTEGER NOT NULL DEFAULT 1,
    kategorie TEXT NOT NULL DEFAULT 'sonstiges',
    vertragsnr TEXT NOT NULL DEFAULT '',
    erste_rate TEXT NOT NULL DEFAULT '',
    zins_fest_bis TEXT NOT NULL DEFAULT '',
    zinsmethode TEXT NOT NULL DEFAULT '30/360',
    sachwert_id INTEGER REFERENCES sachwert(id) ON DELETE SET NULL,
    sicherheit TEXT NOT NULL DEFAULT '',
    sicherheit_betrag TEXT NOT NULL DEFAULT '',
    in_regelmaessig INTEGER NOT NULL DEFAULT 1
);
-- Ereignisse eines Darlehens; "restschuld" heißt so aus Version 0.1, als es nur Saldoabgleiche gab.
-- art: saldo (Stand laut Bank), auszahlung, sondertilgung, zinssatz (betrag = neuer Satz in %), rate (neue Rate)
CREATE TABLE IF NOT EXISTS restschuld (
    id INTEGER PRIMARY KEY,
    schuld_id INTEGER NOT NULL REFERENCES schuld(id) ON DELETE CASCADE,
    datum TEXT NOT NULL,
    betrag TEXT NOT NULL,
    notiz TEXT NOT NULL DEFAULT '',
    art TEXT NOT NULL DEFAULT 'saldo'
);

-- Verträge aller Art; beitrag mit rhythmus (Monate) erscheint als Ausgabe unter „Regelmäßig“
CREATE TABLE IF NOT EXISTS vertrag (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL,
    kategorie TEXT NOT NULL DEFAULT 'sonstiges',
    name TEXT NOT NULL,
    partner TEXT NOT NULL DEFAULT '',
    vertragsnr TEXT NOT NULL DEFAULT '',
    beginn TEXT NOT NULL DEFAULT '',
    ende TEXT NOT NULL DEFAULT '',
    gekuendigt_zum TEXT NOT NULL DEFAULT '',
    erloschen INTEGER NOT NULL DEFAULT 0,
    kuendigungsfrist TEXT NOT NULL DEFAULT '',
    beitrag TEXT NOT NULL DEFAULT '',
    rhythmus INTEGER NOT NULL DEFAULT 12,
    faellig TEXT NOT NULL DEFAULT '',
    versicherungssumme TEXT NOT NULL DEFAULT '',
    selbstbeteiligung TEXT NOT NULL DEFAULT '',
    konto_id INTEGER REFERENCES konto(id) ON DELETE SET NULL,
    notiz TEXT NOT NULL DEFAULT ''
);

-- Freistellungsaufträge (Sparer-Pauschbetrag je Bank)
CREATE TABLE IF NOT EXISTS freistellung (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL,
    inhaber TEXT NOT NULL DEFAULT '',
    institut TEXT NOT NULL,
    betrag TEXT NOT NULL,
    gueltig_ab TEXT NOT NULL,
    gueltig_bis TEXT NOT NULL DEFAULT '',
    gemeinsam INTEGER NOT NULL DEFAULT 0,
    notiz TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS wiederkehrend (
    id INTEGER PRIMARY KEY,
    benutzer TEXT NOT NULL,
    name TEXT NOT NULL,
    art TEXT NOT NULL DEFAULT 'ausgabe',
    betrag TEXT NOT NULL,
    rhythmus INTEGER NOT NULL DEFAULT 1,
    erste TEXT NOT NULL,
    ende TEXT NOT NULL DEFAULT '',
    konto_id INTEGER REFERENCES konto(id) ON DELETE SET NULL,
    kategorie TEXT NOT NULL DEFAULT 'sonstiges',
    notiz TEXT NOT NULL DEFAULT '',
    aktiv INTEGER NOT NULL DEFAULT 1,
    variabel INTEGER NOT NULL DEFAULT 0,
    sachwert_id INTEGER REFERENCES sachwert(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS einstellung (
    schluessel TEXT PRIMARY KEY,
    wert TEXT NOT NULL
);
"""


def datenverzeichnis() -> Path:
    pfad = Path(os.environ.get("VERMOEGEN_DATEN", "./daten"))
    pfad.mkdir(parents=True, exist_ok=True)
    return pfad


def verbinden(pfad=None) -> sqlite3.Connection:
    pfad = pfad or datenverzeichnis() / "vermoegen.db"
    con = sqlite3.connect(pfad, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


# Neue Spalten je Version: (Tabelle, Spalte, Definition). Angelegt wird nur, was fehlt; eine Tabelle, die
# SCHEMA gerade erst erzeugt hat, hat die Spalte schon.
MIGRATIONEN = {
    2: [("wertpapier", "letzter_abruf", "TEXT NOT NULL DEFAULT ''")],
    3: [(t, "benutzer", "TEXT NOT NULL DEFAULT ''") for t in ("konto", "depot", "sachwert", "schuld")]
       + [("wertpapier", "angelegt_von", "TEXT NOT NULL DEFAULT ''")],
    4: [("depot", "depotnummer", "TEXT NOT NULL DEFAULT ''"),
        ("depot", "konto_id", "INTEGER REFERENCES konto(id) ON DELETE SET NULL")]
       + [("sachwert", s, "TEXT NOT NULL DEFAULT ''") for s in (
           "anschaffung_datum", "anschaffung_preis", "nutzung", "adresse", "grundbuch", "abteilung2", "abteilung3")]
       + [("schuld", "kategorie", "TEXT NOT NULL DEFAULT 'sonstiges'"), ("schuld", "vertragsnr", "TEXT NOT NULL DEFAULT ''"),
          ("schuld", "erste_rate", "TEXT NOT NULL DEFAULT ''"), ("schuld", "zins_fest_bis", "TEXT NOT NULL DEFAULT ''"),
          ("schuld", "zinsmethode", "TEXT NOT NULL DEFAULT '30/360'"),
          ("schuld", "sachwert_id", "INTEGER REFERENCES sachwert(id) ON DELETE SET NULL"),
          ("schuld", "sicherheit", "TEXT NOT NULL DEFAULT ''"), ("schuld", "sicherheit_betrag", "TEXT NOT NULL DEFAULT ''"),
          ("schuld", "in_regelmaessig", "INTEGER NOT NULL DEFAULT 1"),
          ("restschuld", "art", "TEXT NOT NULL DEFAULT 'saldo'"),
          ("wiederkehrend", "variabel", "INTEGER NOT NULL DEFAULT 0"),
          ("wiederkehrend", "sachwert_id", "INTEGER REFERENCES sachwert(id) ON DELETE SET NULL")],
}

# Indizes erst nach den Migrationen, weil sie Spalten aus späteren Versionen brauchen
INDIZES = [f"CREATE INDEX IF NOT EXISTS {t}_benutzer ON {t} (benutzer)"
           for t in ("konto", "depot", "sachwert", "schuld", "wiederkehrend", "vertrag", "freistellung")]


def einrichten(con: sqlite3.Connection) -> None:
    neu = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'einstellung'").fetchone() is None
    con.executescript(SCHEMA)
    if neu:
        stand = SCHEMA_VERSION
    else:
        zeile = con.execute("SELECT wert FROM einstellung WHERE schluessel = 'schema'").fetchone()
        stand = int(zeile[0]) if zeile else 1
    for version in range(stand + 1, SCHEMA_VERSION + 1):
        for tabelle, spalte, definition in MIGRATIONEN.get(version, []):
            vorhanden = {r[1] for r in con.execute(f"PRAGMA table_info({tabelle})")}
            if spalte not in vorhanden:
                con.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} {definition}")
    for sql in INDIZES:
        con.execute(sql)
    con.execute(
        "INSERT INTO einstellung (schluessel, wert) VALUES ('schema', ?) "
        "ON CONFLICT (schluessel) DO UPDATE SET wert = excluded.wert", (str(SCHEMA_VERSION),)
    )
    con.commit()
