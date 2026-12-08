"""Regelmäßige Einnahmen und Ausgaben: planen und auswerten, nie buchen.

Ein Eintrag hat einen Betrag (immer positiv), eine Art (Einnahme oder Ausgabe), einen Rhythmus in Monaten und
eine erste Fälligkeit. Daraus ergeben sich die Fälligkeiten, der Betrag je Monat und die Prognose der Konten.
"""

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import berechnung as b
from .geld import CENT, Eingabefehler, NULL, datum, text_aus, zahl

ARTEN = {"einnahme": "Einnahme", "ausgabe": "Ausgabe"}
RHYTHMEN = {1: "monatlich", 2: "alle 2 Monate", 3: "vierteljährlich", 6: "halbjährlich", 12: "jährlich"}
KATEGORIEN = {
    "gehalt": "Gehalt / Lohn", "rente": "Rente / Pension", "miete_ein": "Mieteinnahme", "kindergeld": "Kindergeld",
    "wohnen": "Wohnen / Miete", "energie": "Strom / Gas / Wasser", "versicherung": "Versicherung",
    "mobilitaet": "Mobilität", "kommunikation": "Telefon / Internet", "abo": "Abo / Mitgliedschaft",
    "lebenshaltung": "Lebenshaltung", "gesundheit": "Gesundheit", "kinder": "Kinder", "steuer": "Steuern / Gebühren",
    "kredit": "Kreditrate", "sparen": "Sparen / Sparplan", "kapital": "Kapitalerträge / Dividenden",
    "sonstiges": "Sonstiges",
}


def _monat_plus(tag: date, monate: int, tag_im_monat: int) -> date:
    j, m = divmod(tag.year * 12 + tag.month - 1 + monate, 12)
    return date(j, m + 1, min(tag_im_monat, calendar.monthrange(j, m + 1)[1]))


def faelligkeiten(eintrag, von: str, bis: str) -> list[str]:
    """Fälligkeiten im Zeitraum [von, bis], beide einschließlich."""
    if not eintrag["aktiv"]:
        return []
    erste = date.fromisoformat(eintrag["erste"])
    ende = min(bis, eintrag["ende"]) if eintrag["ende"] else bis
    rhythmus = max(int(eintrag["rhythmus"]), 1)
    ergebnis, k = [], 0
    if von > eintrag["erste"]:
        # direkt in die Nähe von "von" springen statt jede Fälligkeit seit Beginn durchzugehen
        v = date.fromisoformat(von)
        k = max(((v.year - erste.year) * 12 + v.month - erste.month) // rhythmus - 1, 0)
    while True:
        tag = _monat_plus(erste, k * rhythmus, erste.day).isoformat()
        if tag > ende:
            return ergebnis
        if tag >= von:
            ergebnis.append(tag)
        k += 1


def vorzeichen(eintrag) -> Decimal:
    betrag = zahl(eintrag["betrag"])
    return betrag if eintrag["art"] == "einnahme" else -betrag


def je_monat(eintrag) -> Decimal:
    """Durchschnittlicher Betrag je Monat, Ausgaben negativ."""
    return vorzeichen(eintrag) / max(int(eintrag["rhythmus"]), 1)


def zwoelf_monate(von: str) -> str:
    """Letzter Tag des Zwölfmonatsfensters ab "von"."""
    return date.fromordinal(_monat_plus(date.fromisoformat(von), 12, date.fromisoformat(von).day).toordinal() - 1
                            ).isoformat()


def im_schnitt(eintrag, von: str) -> Decimal:
    """Durchschnitt je Monat über die nächsten zwölf Monate ab "von", Ausgaben negativ.

    So zählen Posten, die erst beginnen, enden oder seltener als monatlich fällig sind, mit ihrem tatsächlichen
    Anteil, und eine Betragsänderung zu einem Datum (alter Eintrag endet, neuer beginnt) zählt nicht doppelt.
    """
    return vorzeichen(eintrag) * len(faelligkeiten(eintrag, von, zwoelf_monate(von))) / 12


def _monatsende_in(tag: str, monate: int) -> str:
    d = _monat_plus(date.fromisoformat(tag), monate, 31)
    return d.isoformat()


@dataclass
class Auswertung:
    einnahmen: Decimal
    ausgaben: Decimal  # positiv
    sparen: Decimal  # in den Ausgaben enthalten
    tilgung: Decimal  # Kreditraten, in den Ausgaben enthalten
    ein_variabel: Decimal = NULL  # variable Pauschalen, in den Einnahmen enthalten
    aus_variabel: Decimal = NULL  # variable Pauschalen (z. B. Lebensmittel), in den Ausgaben enthalten

    @property
    def ein_regelmaessig(self) -> Decimal:
        return self.einnahmen - self.ein_variabel

    @property
    def aus_regelmaessig(self) -> Decimal:
        return self.ausgaben - self.aus_variabel

    @property
    def verbleibt_regelmaessig(self) -> Decimal:
        """Was nach den festen Posten bleibt, bevor variable Pauschalen abgehen."""
        return self.ein_regelmaessig - self.aus_regelmaessig

    @property
    def ueberschuss(self) -> Decimal:
        return self.einnahmen - self.ausgaben

    @property
    def sparquote(self) -> Decimal | None:
        """Anteil der Einnahmen, der gespart wird: Sparposten plus Überschuss."""
        if self.einnahmen <= 0:
            return None
        return (self.sparen + self.ueberschuss) / self.einnahmen * 100


def eintraege(con, benutzer: str, *, nur_aktive=False):
    sql = "SELECT w.*, k.name AS konto_name FROM wiederkehrend w LEFT JOIN konto k ON k.id = w.konto_id " \
          "WHERE w.benutzer = ?" + (" AND w.aktiv = 1" if nur_aktive else "") + " ORDER BY w.art, w.name"
    return con.execute(sql, (benutzer,)).fetchall()


def auswerten(liste, stichtag: str | None = None) -> Auswertung:
    """Durchschnitt je Monat über die nächsten zwölf Monate ab dem Stichtag."""
    stichtag = stichtag or b.heute()
    ein = aus = sparen = tilgung = ein_var = aus_var = NULL
    for e in liste:
        m = im_schnitt(e, stichtag)
        variabel = bool(_feld(e, "variabel"))
        if m > 0:
            ein += m
            ein_var += m if variabel else NULL
        else:
            aus -= m
            aus_var -= m if variabel else NULL
            if e["kategorie"] == "sparen":
                sparen -= m
            elif e["kategorie"] == "kredit":
                tilgung -= m
    q = lambda x: x.quantize(CENT)  # noqa: E731
    return Auswertung(q(ein), q(aus), q(sparen), q(tilgung), q(ein_var), q(aus_var))


def _feld(e, name, vorgabe=0):
    try:
        return e[name]
    except (KeyError, IndexError):
        return vorgabe


def eintrag(**werte) -> dict:
    """Ein berechneter Posten mit allen Feldern eines gespeicherten (für automatische Posten)."""
    grund = {"id": None, "name": "", "art": "ausgabe", "betrag": "0", "rhythmus": 1, "erste": b.heute(), "ende": "",
             "kategorie": "sonstiges", "konto_id": None, "konto_name": None, "notiz": "", "aktiv": 1, "variabel": 0,
             "sachwert_id": None, "quelle": "", "automatisch": True}
    grund.update(werte)
    return grund


def automatische(con, benutzer: str, heute: str | None = None) -> list[dict]:
    """Posten, die sich aus anderen Daten ergeben: Darlehensraten, Dividenden (Ø 12 Monate), Vertragsbeiträge."""
    from . import darlehen
    heute = heute or b.heute()
    ergebnis = []
    for s in con.execute("SELECT * FROM schuld WHERE benutzer = ? AND aktiv = 1 AND in_regelmaessig = 1 ORDER BY name",
                         (benutzer,)):
        zeilen = b.schuld_plan(con, s)
        kuenftig = [z for z in zeilen if z.datum >= heute and z.art in ("zahlung", "zinsen")]
        if not kuenftig:
            continue
        k = darlehen.kennzahlen(s, zeilen, heute)
        betrag = k.rate if k.rate > 0 and kuenftig[0].art == "zahlung" else kuenftig[0].zahlung
        # ab der ersten Zahlung, damit auch vergangene Monate (Jahresübersicht) die Rate enthalten
        erste = next(z.datum for z in zeilen if z.art in ("zahlung", "zinsen"))
        ergebnis.append(eintrag(
            name=f"Darlehensrate {s['name']}", betrag=text_aus(betrag), erste=erste,
            ende=kuenftig[-1].datum, kategorie="kredit", sachwert_id=s["sachwert_id"], quelle=f"schulden/{s['id']}",
            notiz="aus dem Tilgungsplan"))
    vor_jahr = date.fromordinal(date.fromisoformat(heute).toordinal() - 365).isoformat()
    for d in con.execute("SELECT d.*, k.name AS konto_name FROM depot d LEFT JOIN konto k ON k.id = d.konto_id "
                         "WHERE d.benutzer = ? AND d.aktiv = 1 ORDER BY d.name", (benutzer,)):
        summe = NULL
        for t in con.execute("SELECT betrag, gebuehren, steuern FROM transaktion WHERE depot_id = ? AND art = 'dividende' "
                             "AND datum > ? AND datum <= ?", (d["id"], vor_jahr, heute)):
            summe += zahl(t["betrag"]) - zahl(t["gebuehren"]) - zahl(t["steuern"])
        if summe > 0:
            ergebnis.append(eintrag(
                name=f"Dividenden {d['name']}", art="einnahme", betrag=text_aus((summe / 12).quantize(CENT)),
                erste=date.fromordinal(date.fromisoformat(heute).toordinal() - 364).isoformat(), kategorie="kapital", konto_id=d["konto_id"], konto_name=d["konto_name"],
                quelle=f"depots/{d['id']}", notiz="Ø der letzten 12 Monate, netto"))
    for v in con.execute("SELECT v.*, k.name AS konto_name FROM vertrag v LEFT JOIN konto k ON k.id = v.konto_id "
                         "WHERE v.benutzer = ? AND v.erloschen = 0 AND v.beitrag <> '' ORDER BY v.name", (benutzer,)):
        betrag = zahl(v["beitrag"], leer_ist_null=True)
        if betrag <= 0:
            continue
        ende = min(x for x in (v["ende"], v["gekuendigt_zum"]) if x) if (v["ende"] or v["gekuendigt_zum"]) else ""
        if ende and ende < heute:
            continue
        rhythmus = int(v["rhythmus"]) if int(v["rhythmus"] or 0) in RHYTHMEN else 12
        erste = v["faellig"] or v["beginn"] or heute
        ergebnis.append(eintrag(
            name=v["name"] + (f" ({v['partner']})" if v["partner"] else ""), betrag=text_aus(betrag),
            rhythmus=rhythmus, erste=erste, ende=ende, kategorie=VERTRAG_KATEGORIE.get(v["kategorie"], "sonstiges"),
            konto_id=v["konto_id"], konto_name=v["konto_name"], quelle=f"vertraege/{v['id']}", notiz="aus den Verträgen"))
    return ergebnis


# Vertragskategorie -> Kategorie des Ausgabepostens
VERTRAG_KATEGORIE = {"versicherung": "versicherung", "miete": "wohnen", "energie": "energie",
                     "kommunikation": "kommunikation", "abo": "abo", "dienstleistung": "sonstiges"}


def alle(con, benutzer: str, heute: str | None = None) -> list:
    """Aktive gespeicherte und automatische Posten, für Auswertung und Prognose."""
    return list(eintraege(con, benutzer, nur_aktive=True)) + automatische(con, benutzer, heute)


def jahresverlauf(liste, jahr: int) -> list[tuple[int, Decimal, Decimal]]:
    """[(Monat, Einnahmen, Ausgaben)] der Fälligkeiten im Kalenderjahr, Ausgaben positiv."""
    monate = {m: [NULL, NULL] for m in range(1, 13)}
    for e in liste:
        for tag in faelligkeiten(e, f"{jahr}-01-01", f"{jahr}-12-31"):
            w = vorzeichen(e)
            monate[int(tag[5:7])][0 if w > 0 else 1] += abs(w)
    return [(m, ein, aus) for m, (ein, aus) in monate.items()]


def nach_kategorie(liste, stichtag: str | None = None) -> list[tuple[str, str, Decimal]]:
    """[(art, kategorie, betrag je Monat)] absteigend nach Betrag."""
    stichtag = stichtag or b.heute()
    summen: dict[tuple[str, str], Decimal] = {}
    for e in liste:
        m = im_schnitt(e, stichtag)
        if m:
            schluessel = (e["art"], e["kategorie"])
            summen[schluessel] = summen.get(schluessel, NULL) + abs(m)
    return sorted(((a, k, w.quantize(CENT)) for (a, k), w in summen.items()), key=lambda x: (x[0], -x[2]))


def naechste(liste, tage: int = 60, von: str | None = None) -> list[tuple[str, object]]:
    """Fälligkeiten der nächsten Tage, nach Datum sortiert."""
    von = von or b.heute()
    bis = date.fromordinal(date.fromisoformat(von).toordinal() + tage).isoformat()
    ergebnis = [(tag, e) for e in liste for tag in faelligkeiten(e, von, bis)]
    return sorted(ergebnis, key=lambda x: (x[0], x[1]["name"]))


def prognose(con, liste, benutzer: str, monate: int = 12, von: str | None = None) -> list[tuple[str, Decimal]]:
    """Summe der aktiven Konten heute, fortgeschrieben mit den Fälligkeiten bis zu den nächsten Monatsenden.

    Nur geplante Posten; einmalige Umsätze und Kursänderungen kennt die Prognose nicht.
    """
    von = von or b.heute()
    start = b.vermoegen(con, von, benutzer=benutzer).summe_konten
    enden = [_monatsende_in(von, i) for i in range(monate + 1)]
    enden = [e for e in enden if e > von]
    morgen = date.fromordinal(date.fromisoformat(von).toordinal() + 1).isoformat()
    bewegungen = sorted((tag, vorzeichen(e)) for e in liste for tag in faelligkeiten(e, morgen, enden[-1]))
    punkte, stand, i = [(von, start)], start, 0
    for ende in enden:
        while i < len(bewegungen) and bewegungen[i][0] <= ende:
            stand += bewegungen[i][1]
            i += 1
        punkte.append((ende, stand))
    return punkte


# ---------------------------------------------------------------- Schreiben (Weboberfläche und MCP)

def pruefen(werte: dict) -> dict:
    """Prüft und normalisiert die Felder eines Eintrags; wirft Eingabefehler."""
    ergebnis = {}
    name = (werte.get("name") or "").strip()[:200]
    if not name:
        raise Eingabefehler("Bezeichnung fehlt.")
    ergebnis["name"] = name
    art = (werte.get("art") or "ausgabe").strip().lower()
    if art not in ARTEN:
        raise Eingabefehler("Art muss einnahme oder ausgabe sein.")
    ergebnis["art"] = art
    betrag = abs(zahl(werte.get("betrag") if werte.get("betrag") is not None else ""))
    if betrag == 0:
        raise Eingabefehler("Der Betrag darf nicht null sein.")
    ergebnis["betrag"] = text_aus(betrag)
    try:
        rhythmus = int(werte.get("rhythmus") or 1)
    except (TypeError, ValueError):
        raise Eingabefehler("Rhythmus in Monaten angeben (1, 2, 3, 6 oder 12).") from None
    if rhythmus not in RHYTHMEN:
        raise Eingabefehler("Rhythmus in Monaten angeben (1, 2, 3, 6 oder 12).")
    ergebnis["rhythmus"] = rhythmus
    ergebnis["erste"] = datum(werte.get("erste") or b.heute())
    ergebnis["ende"] = datum(werte["ende"]) if werte.get("ende") else ""
    if ergebnis["ende"] and ergebnis["ende"] < ergebnis["erste"]:
        raise Eingabefehler("Das Ende liegt vor der ersten Fälligkeit.")
    kategorie = (werte.get("kategorie") or ("gehalt" if art == "einnahme" else "sonstiges")).strip().lower()
    if kategorie not in KATEGORIEN:
        raise Eingabefehler("Kategorie muss eine von " + ", ".join(KATEGORIEN) + " sein.")
    ergebnis["kategorie"] = kategorie
    ergebnis["notiz"] = (werte.get("notiz") or "").strip()[:500]
    ergebnis["variabel"] = 1 if werte.get("variabel") not in (None, 0, False, "0", "", "false") else 0
    ergebnis["aktiv"] = 1 if werte.get("aktiv", 1) not in (0, False, "0", "") else 0
    return ergebnis


def anlegen(con, benutzer: str, werte: dict, konto_id: int | None = None, sachwert_id: int | None = None) -> int:
    daten = pruefen(werte)
    if not daten["aktiv"]:
        daten["aktiv"] = 1
    cur = con.execute(
        "INSERT INTO wiederkehrend (benutzer, name, art, betrag, rhythmus, erste, ende, konto_id, kategorie, notiz, "
        "aktiv, variabel, sachwert_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (benutzer, daten["name"], daten["art"], daten["betrag"], daten["rhythmus"], daten["erste"], daten["ende"],
         konto_id, daten["kategorie"], daten["notiz"], daten["aktiv"], daten["variabel"], sachwert_id))
    con.commit()
    return cur.lastrowid


def aendern(con, eintrag, *, betrag=None, ende=None, aktiv=None, ab=None) -> dict:
    """Begrenzte Änderung für die MCP-Schnittstelle: Betrag, Ende, aktiv.

    Mit "ab" und neuem Betrag endet der alte Eintrag am Vortag und ein neuer beginnt an der nächsten Fälligkeit ab
    diesem Tag, damit die Vergangenheit stimmt (z. B. Gehaltserhöhung).
    """
    aenderung: dict = {}
    if ende is not None:
        aenderung["ende"] = datum(ende) if ende else ""
        if aenderung["ende"] and aenderung["ende"] < eintrag["erste"]:
            raise Eingabefehler("Das Ende liegt vor der ersten Fälligkeit.")
    if aktiv is not None:
        aenderung["aktiv"] = 1 if aktiv else 0
    neuer_betrag = None
    if betrag is not None:
        neuer_betrag = abs(zahl(betrag))
        if neuer_betrag == 0:
            raise Eingabefehler("Der Betrag darf nicht null sein; zum Beenden ein Ende setzen.")
    if not aenderung and neuer_betrag is None:
        raise Eingabefehler("Nichts zu ändern: betrag, ende oder aktiv angeben.")
    nachfolger = None
    if neuer_betrag is not None and ab:
        ab = datum(ab)
        kuenftige = (faelligkeiten(dict(eintrag, aktiv=1), ab, _monatsende_in(ab, int(eintrag["rhythmus"])))
                     if ab > eintrag["erste"] else [])
        if kuenftige and not (eintrag["ende"] and kuenftige[0] > eintrag["ende"]):
            vortag = date.fromordinal(date.fromisoformat(kuenftige[0]).toordinal() - 1).isoformat()
            werte = dict(eintrag)
            werte.update(betrag=text_aus(neuer_betrag), erste=kuenftige[0], aktiv=1)
            werte.update({k: v for k, v in aenderung.items() if k == "ende"})
            con.execute("UPDATE wiederkehrend SET ende = ? WHERE id = ?", (vortag, eintrag["id"]))
            nachfolger = anlegen(con, eintrag["benutzer"], werte, eintrag["konto_id"], eintrag["sachwert_id"])
            aenderung.pop("ende", None)
        else:
            aenderung["betrag"] = text_aus(neuer_betrag)
    elif neuer_betrag is not None:
        aenderung["betrag"] = text_aus(neuer_betrag)
    if aenderung:
        con.execute(f"UPDATE wiederkehrend SET {', '.join(k + ' = ?' for k in aenderung)} WHERE id = ?",
                    [*aenderung.values(), eintrag["id"]])
    con.commit()
    return {"geaendert": sorted(aenderung), "nachfolger_id": nachfolger}
