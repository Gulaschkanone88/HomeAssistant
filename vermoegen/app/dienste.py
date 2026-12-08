"""Schreibende Vorgänge mit Prüfung, gemeinsam für Weboberfläche und MCP-Schnittstelle.

Jede Funktion prüft ihre Eingaben, wirft bei Fehlern Eingabefehler mit lesbarer Meldung und schreibt
erst, wenn alles stimmt. Committet wird hier, damit beide Wege dasselbe Verhalten haben.
"""

from decimal import Decimal

from . import berechnung as b
from .geld import Eingabefehler, NULL, datum, text_aus, zahl

TRANSAKTIONSARTEN = ("kauf", "verkauf", "dividende", "einlieferung", "auslieferung")


def _text(wert, maximal=500) -> str:
    return (wert or "").strip()[:maximal] if isinstance(wert, str) else ("" if wert is None else str(wert)[:maximal])


TABELLEN_MIT_BENUTZER = ("konto", "depot", "sachwert", "schuld", "wiederkehrend", "vertrag", "freistellung")

# Wertpapiere sind gemeinsame Stammdaten (eine ISIN, eine Kursreihe). Sichtbar ist eins für den Benutzer, der es
# angelegt hat oder es in einem seiner Depots führt.
SICHTBARE_WERTPAPIERE = """(angelegt_von = :benutzer OR id IN (
    SELECT t.wertpapier_id FROM transaktion t JOIN depot d ON d.id = t.depot_id WHERE d.benutzer = :benutzer))"""


def finden(con, tabelle: str, schluessel, bezeichnung: str, *, benutzer: str):
    """Sucht einen Posten des Benutzers über die Nummer oder den Namen (ohne Groß-/Kleinschreibung, auch Teilname)."""
    if tabelle not in TABELLEN_MIT_BENUTZER:
        raise ValueError(tabelle)
    if not benutzer:
        raise Eingabefehler("Unbekannter Benutzer.")
    if schluessel is None or schluessel == "":
        zeilen = con.execute(f"SELECT * FROM {tabelle} WHERE aktiv = 1 AND benutzer = ? ORDER BY id",
                             (benutzer,)).fetchall()
        if len(zeilen) == 1:
            return zeilen[0]
        raise Eingabefehler(f"{bezeichnung} angeben; vorhanden: " + ", ".join(z["name"] for z in zeilen) if zeilen
                            else f"Es gibt noch keine {bezeichnung}.")
    if isinstance(schluessel, int) or str(schluessel).isdigit():
        zeile = con.execute(f"SELECT * FROM {tabelle} WHERE id = ? AND benutzer = ?",
                            (int(schluessel), benutzer)).fetchone()
        if zeile:
            return zeile
    name = str(schluessel).strip().casefold()
    zeilen = con.execute(f"SELECT * FROM {tabelle} WHERE benutzer = ? ORDER BY aktiv DESC, id", (benutzer,)).fetchall()
    genau = [z for z in zeilen if z["name"].casefold() == name]
    if len(genau) == 1:
        return genau[0]
    teil = [z for z in zeilen if name in z["name"].casefold()]
    if len(teil) == 1:
        return teil[0]
    if teil:
        raise Eingabefehler(f"{bezeichnung} „{schluessel}“ ist nicht eindeutig: " + ", ".join(z["name"] for z in teil))
    raise Eingabefehler(f"{bezeichnung} „{schluessel}“ nicht gefunden; vorhanden: "
                        + ", ".join(z["name"] for z in zeilen))


def umsatz(con, konto_id: int, tag, betrag, text="", gegenpartei="", *, doppelt_erlaubt=True) -> int:
    tag, betrag = datum(tag), zahl(betrag)
    if betrag == 0:
        raise Eingabefehler("Der Betrag darf nicht null sein.")
    text, gegenpartei = _text(text), _text(gegenpartei, 200)
    if not doppelt_erlaubt and con.execute(
        "SELECT 1 FROM umsatz WHERE konto_id = ? AND datum = ? AND betrag = ? AND text = ?",
        (konto_id, tag, text_aus(betrag), text),
    ).fetchone():
        raise Eingabefehler("Dieser Umsatz (Datum, Betrag, Text) ist schon eingetragen.")
    cur = con.execute("INSERT INTO umsatz (konto_id, datum, betrag, text, gegenpartei) VALUES (?, ?, ?, ?, ?)",
                      (konto_id, tag, text_aus(betrag), text, gegenpartei))
    con.commit()
    return cur.lastrowid


def saldo_abgleichen(con, konto, tag, ist) -> Decimal:
    """Trägt die Differenz zum tatsächlichen Kontostand als Korrekturbuchung ein und gibt sie zurück."""
    tag, ist = datum(tag), zahl(ist)
    if tag <= konto["anfangsdatum"]:
        raise Eingabefehler("Das Datum muss nach dem Anfangsdatum des Kontos liegen. Sonst den Anfangssaldo ändern.")
    differenz = ist - b.konto_saldo(con, konto, tag)
    if differenz != 0:
        con.execute(
            "INSERT INTO umsatz (konto_id, datum, betrag, text, quelle) VALUES (?, ?, ?, 'Saldenabgleich', 'abgleich')",
            (konto["id"], tag, text_aus(differenz)),
        )
        con.commit()
    return differenz


def wertpapier_sichtbar(con, wertpapier_id_: int, benutzer: str):
    return con.execute(f"SELECT * FROM wertpapier WHERE id = :id AND {SICHTBARE_WERTPAPIERE}",
                       {"id": wertpapier_id_, "benutzer": benutzer}).fetchone()


def wertpapier_id(con, isin: str, name: str = "", *, benutzer: str) -> tuple[int, bool]:
    isin = (isin or "").upper().replace(" ", "")
    if len(isin) != 12 or not isin[:2].isalpha():
        raise Eingabefehler("Die ISIN hat 12 Zeichen und beginnt mit dem Länderkürzel.")
    zeile = con.execute("SELECT id FROM wertpapier WHERE isin = ?", (isin,)).fetchone()
    if zeile:
        return zeile["id"], False
    cur = con.execute("INSERT INTO wertpapier (name, isin, angelegt_von) VALUES (?, ?, ?)",
                      (_text(name, 200) or isin, isin, benutzer))
    return cur.lastrowid, True


def transaktion(con, depot_id: int, art, tag, isin, name="", stueck=None, kurs=None, betrag=None,
                gebuehren=None, steuern=None, notiz="", *, benutzer: str, doppelt_erlaubt=True) -> tuple[int, int, bool]:
    """Gibt (transaktion_id, wertpapier_id, wertpapier_neu) zurück."""
    if art not in TRANSAKTIONSARTEN:
        raise Eingabefehler("Art muss eine von " + ", ".join(TRANSAKTIONSARTEN) + " sein.")
    werte = {f: abs(zahl(v if v is not None else "", leer_ist_null=True))
             for f, v in (("stueck", stueck), ("kurs", kurs), ("betrag", betrag), ("gebuehren", gebuehren),
                          ("steuern", steuern))}
    tag = datum(tag)
    if art != "dividende" and werte["stueck"] == 0:
        raise Eingabefehler("Stückzahl fehlt.")
    if art in ("kauf", "verkauf") and werte["kurs"] == 0 and werte["betrag"] == 0:
        raise Eingabefehler("Kurs je Stück oder Kurswert angeben.")
    if art == "dividende" and werte["betrag"] == 0:
        raise Eingabefehler("Betrag der Ausschüttung fehlt.")
    if art != "dividende":
        if werte["kurs"] == 0:
            werte["kurs"] = werte["betrag"] / werte["stueck"]
        if werte["betrag"] == 0:
            werte["betrag"] = werte["kurs"] * werte["stueck"]
    wp, neu = wertpapier_id(con, isin, name, benutzer=benutzer)
    if art in ("verkauf", "auslieferung"):
        bestand = next((p.stueck for p in b.depot_positionen(con, depot_id, tag) if p.wertpapier_id == wp), NULL)
        if werte["stueck"] > bestand:
            con.rollback()
            raise Eingabefehler(f"Im Depot liegen am {tag} nur {bestand.normalize()} Stück.")
    gespeichert = {k: text_aus(v) for k, v in werte.items()}
    if not doppelt_erlaubt and con.execute(
        "SELECT 1 FROM transaktion WHERE depot_id = ? AND wertpapier_id = ? AND datum = ? AND art = ? "
        "AND stueck = ? AND betrag = ?", (depot_id, wp, tag, art, gespeichert["stueck"], gespeichert["betrag"]),
    ).fetchone():
        con.rollback()
        raise Eingabefehler("Diese Transaktion ist schon eingetragen.")
    cur = con.execute(
        "INSERT INTO transaktion (depot_id, wertpapier_id, datum, art, stueck, kurs, betrag, gebuehren, steuern, notiz) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (depot_id, wp, tag, art, gespeichert["stueck"], gespeichert["kurs"], gespeichert["betrag"],
         gespeichert["gebuehren"], gespeichert["steuern"], _text(notiz)),
    )
    con.commit()
    return cur.lastrowid, wp, neu


def kurs(con, wertpapier_id_: int, tag, wert) -> None:
    tag, wert = datum(tag), zahl(wert)
    if wert <= 0:
        raise Eingabefehler("Der Kurs muss größer als null sein.")
    con.execute(
        "INSERT INTO kurs (wertpapier_id, datum, kurs, quelle) VALUES (?, ?, ?, 'manuell') "
        "ON CONFLICT (wertpapier_id, datum) DO UPDATE SET kurs = excluded.kurs, quelle = 'manuell'",
        (wertpapier_id_, tag, text_aus(wert)),
    )
    con.commit()


def bewertung(con, sachwert_id: int, tag, wert, notiz="") -> int:
    tag, wert = datum(tag), zahl(wert)
    if wert < 0:
        raise Eingabefehler("Der Wert darf nicht negativ sein.")
    cur = con.execute("INSERT INTO bewertung (sachwert_id, datum, wert, notiz) VALUES (?, ?, ?, ?)",
                      (sachwert_id, tag, text_aus(wert), _text(notiz)))
    con.commit()
    return cur.lastrowid


def restschuld(con, schuld_id: int, tag, betrag, notiz="", art="saldo") -> int:
    """Ereignis eines Darlehens: saldo (Stand laut Bank), auszahlung, sondertilgung, zinssatz (in %), rate."""
    from .darlehen import EREIGNISARTEN
    art = art or "saldo"
    if art not in EREIGNISARTEN:
        raise Eingabefehler(f"Art: erlaubt sind {', '.join(EREIGNISARTEN)}")
    tag, betrag = datum(tag), abs(zahl(betrag))
    if art in ("auszahlung", "sondertilgung") and betrag == 0:
        raise Eingabefehler("Betrag: muss größer als 0 sein")
    if art == "zinssatz" and betrag > 30:
        raise Eingabefehler("Zinssatz: bitte in Prozent angeben, z. B. 3,5")
    cur = con.execute("INSERT INTO restschuld (schuld_id, datum, betrag, notiz, art) VALUES (?, ?, ?, ?, ?)",
                      (schuld_id, tag, text_aus(betrag), _text(notiz), art))
    con.commit()
    return cur.lastrowid
