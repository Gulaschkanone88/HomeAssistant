"""Tilgungsplan eines Darlehens aus Stammdaten und Ereignissen.

Rechenweg (an echten Bankdaten nachgeprüft, siehe tests/test_darlehen.py):

Zinsen laufen taggenau nach der Zinsmethode (Vorgabe 30/360, die deutsche kaufmännische Methode) auf den
jeweiligen Stand. Jeder Abschnitt mit gleichem Stand und Zinssatz wird für sich auf Cent gerundet. Bezahlt werden
die aufgelaufenen Zinsen am Zahltag jedes Monats: vor der ersten Rate nur die Zinsen, ab der ersten Rate die Rate,
deren Rest den Stand tilgt. Auszahlungen erhöhen den Stand, Sondertilgungen senken ihn, ein Saldoabgleich setzt
ihn auf den Wert der Bank; Zinsen, die bis dahin aufgelaufen sind, bleiben stehen und gehen mit der nächsten Rate ab.
Am selben Tag gilt: erst Zinsen bis zu diesem Tag, dann neue Rate und neuer Zinssatz, dann die Zahlung, dann
Auszahlung, Sondertilgung und Saldoabgleich.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from .geld import CENT, NULL, zahl

ZINSMETHODEN = {"30/360": "30/360 (deutsche kaufmännische Methode)", "act/360": "act/360 (Eurozins)",
                "act/365": "act/365 (taggenau)"}
EREIGNISARTEN = {"saldo": "Saldoabgleich (Stand laut Bank)", "auszahlung": "Auszahlung",
                 "sondertilgung": "Sondertilgung", "zinssatz": "Neuer Zinssatz", "rate": "Neue Rate"}
HOECHSTENS_JAHRE = 60


@dataclass(frozen=True)
class Zeile:
    datum: str
    art: str  # zahlung, zinsen, auszahlung, sondertilgung, saldo, zinssatz, rate
    text: str
    zinssatz: Decimal
    zins: Decimal
    tilgung: Decimal
    zahlung: Decimal
    stand: Decimal
    betrag: Decimal = NULL  # Betrag des Ereignisses (Auszahlung, neue Rate, neuer Satz, Stand laut Bank)


def _r(x: Decimal) -> Decimal:
    return x.quantize(CENT, ROUND_HALF_UP)


def tage(von: date, bis: date, methode: str) -> tuple[int, int]:
    if methode == "act/360":
        return (bis - von).days, 360
    if methode == "act/365":
        return (bis - von).days, 365
    d1 = min(von.day, 30)
    d2 = min(bis.day, 30)
    return (bis.year - von.year) * 360 + (bis.month - von.month) * 30 + d2 - d1, 360


def monat_plus(tag: date, monate: int, tag_im_monat: int) -> date:
    j, m = divmod(tag.year * 12 + tag.month - 1 + monate, 12)
    return date(j, m + 1, min(tag_im_monat, calendar.monthrange(j, m + 1)[1]))


def erste_rate(schuld) -> str:
    """Datum der ersten Rate; ohne Angabe einen Monat nach Beginn."""
    if schuld["erste_rate"]:
        return schuld["erste_rate"]
    b = date.fromisoformat(schuld["beginn"])
    return monat_plus(b, 1, b.day).isoformat()


def _schluessel(schuld) -> tuple:
    felder = ("id", "beginn", "ursprungsbetrag", "zinssatz", "rate", "erste_rate", "zinsmethode")
    return tuple(schuld[f] if f in schuld.keys() else "" for f in felder)


def plan(schuld, ereignisse, bis: str | None = None) -> list[Zeile]:
    """Alle Zeilen des Tilgungsplans bis "bis" oder, ohne "bis", bis das Darlehen getilgt ist (höchstens 60 Jahre)."""
    e = tuple((x["datum"], x["art"], x["betrag"]) for x in ereignisse)
    return list(_plan(_schluessel(schuld), e, bis))


@lru_cache(maxsize=128)
def _plan(s: tuple, ereignisse: tuple, bis: str | None) -> tuple[Zeile, ...]:
    _, beginn, ursprung, zinssatz, rate, erste, methode = s
    methode = methode or "30/360"
    satz = zahl(zinssatz, leer_ist_null=True)
    rate = zahl(rate, leer_ist_null=True)
    erste = date.fromisoformat(erste or erste_rate({"erste_rate": "", "beginn": beginn}))
    zahltag = erste.day

    ereignisse = sorted(ereignisse, key=lambda x: x[0])
    if not any(a == "auszahlung" for _, a, _ in ereignisse):
        ereignisse = [(beginn, "auszahlung", ursprung)] + ereignisse
    je_tag: dict[str, list] = {}
    for d, a, w in ereignisse:
        je_tag.setdefault(d, []).append((a, zahl(w, leer_ist_null=True)))

    verzinst = satz > 0 or rate > 0 or any(a in ("zinssatz", "rate") for _, a, _ in ereignisse)
    start = date.fromisoformat(ereignisse[0][0])
    grenze = date.fromisoformat(bis) if bis else start.replace(year=start.year + HOECHSTENS_JAHRE)
    letztes_ereignis = date.fromisoformat(ereignisse[-1][0])
    erste_auszahlung = date.fromisoformat(next(d for d, a, _ in ereignisse if a == "auszahlung"))

    zeilen: list[Zeile] = []
    stand = NULL
    aufgelaufen = NULL
    letzt = start
    # erster Zahltag nach der ersten Auszahlung
    zahlung_am = monat_plus(erste_auszahlung, 0, zahltag)
    if zahlung_am <= erste_auszahlung:
        zahlung_am = monat_plus(erste_auszahlung, 1, zahltag)
    ereignistage = sorted(date.fromisoformat(d) for d in je_tag)
    i = 0
    while True:
        kandidaten = []
        if i < len(ereignistage):
            kandidaten.append(ereignistage[i])
        if verzinst:
            kandidaten.append(zahlung_am)
        if not kandidaten:
            break
        tag = min(kandidaten)
        if tag > grenze:
            break
        if not bis and tag > letztes_ereignis and stand <= 0 and aufgelaufen == 0:
            break
        # 1. Zinsen bis heute
        t, basis = tage(letzt, tag, methode)
        if stand > 0 and t > 0 and satz:
            aufgelaufen += _r(stand * satz / 100 * t / basis)
        letzt = tag
        heute = je_tag.get(tag.isoformat(), []) if i < len(ereignistage) and ereignistage[i] == tag else []
        if heute:
            i += 1
        # 2. neue Konditionen
        for a, w in heute:
            if a == "rate":
                rate = w
                zeilen.append(Zeile(tag.isoformat(), "rate", f"Neue Rate {_text(w)}", satz, NULL, NULL, NULL, stand, w))
            elif a == "zinssatz":
                satz = w
                zeilen.append(Zeile(tag.isoformat(), "zinssatz", f"Neuer Zinssatz {w.normalize():f} %", satz,
                                    NULL, NULL, NULL, stand, w))
        # 3. Zahlung
        if verzinst and tag == zahlung_am:
            if tag >= erste and rate > 0 and (stand > 0 or aufgelaufen > 0):
                zahlung = min(rate, stand + aufgelaufen)
                tilgung = zahlung - aufgelaufen
                stand -= tilgung
                art_text = "Rate" if zahlung == rate else "Schlussrate"
                zeilen.append(Zeile(tag.isoformat(), "zahlung", art_text, satz, aufgelaufen, tilgung, zahlung, stand))
                aufgelaufen = NULL
            elif aufgelaufen > 0:
                zeilen.append(Zeile(tag.isoformat(), "zinsen", "Zinsen", satz, aufgelaufen, NULL, aufgelaufen, stand))
                aufgelaufen = NULL
            zahlung_am = monat_plus(zahlung_am, 1, zahltag)
        # 4. Bewegungen
        for a, w in heute:
            if a == "auszahlung":
                stand += w
                zeilen.append(Zeile(tag.isoformat(), a, f"Auszahlung {_text(w)}", satz, NULL, NULL, NULL, stand, w))
            elif a == "sondertilgung":
                w = min(w, stand)
                stand -= w
                zeilen.append(Zeile(tag.isoformat(), a, f"Sondertilgung {_text(w)}", satz, NULL, w, w, stand, w))
            elif a == "saldo":
                stand = w
                zeilen.append(Zeile(tag.isoformat(), a, f"Saldoabgleich, Stand laut Bank {_text(w)}", satz,
                                    NULL, NULL, NULL, stand, w))
    return tuple(zeilen)


def _text(w: Decimal) -> str:
    from .geld import euro
    return euro(w)


def stand_am(zeilen: list[Zeile], stichtag: str) -> Decimal:
    stand = NULL
    for z in zeilen:
        if z.datum > stichtag:
            break
        stand = z.stand
    return max(stand, NULL)


@dataclass
class Kennzahlen:
    stand: Decimal
    ende: str | None  # letzte Zahlung, None wenn in 60 Jahren nicht getilgt
    zinsen_bisher: Decimal
    zinsen_rest: Decimal
    zinsen_jahr: Decimal
    tilgung_jahr: Decimal
    stand_zinsbindung: Decimal | None
    rate: Decimal
    zinssatz: Decimal
    ausgezahlt: Decimal
    berechnet_ab: str | None  # letzter Stand von der Bank (Saldo oder Auszahlung), ab dem gerechnet wird


def kennzahlen(schuld, zeilen: list[Zeile], heute: str) -> Kennzahlen:
    stand = stand_am(zeilen, heute)
    zahlungen = [z for z in zeilen if z.art in ("zahlung", "zinsen")]
    ende = None
    if zeilen and zeilen[-1].stand <= 0 and zahlungen:
        ende = zahlungen[-1].datum
    jahr = heute[:4]
    zinsbindung = schuld["zins_fest_bis"] if "zins_fest_bis" in schuld.keys() else ""
    rate = zahl(schuld["rate"], leer_ist_null=True)
    satz = zahl(schuld["zinssatz"], leer_ist_null=True)
    for z in zeilen:
        if z.datum > heute:
            break
        satz = z.zinssatz
        if z.art == "rate":
            rate = z.betrag
    basis = [z for z in zeilen if z.datum <= heute and z.art in ("saldo", "auszahlung")]
    gerechnet = basis and any(z.art == "zahlung" and z.datum > basis[-1].datum and z.datum <= heute for z in zeilen)
    return Kennzahlen(
        stand=stand,
        ende=ende,
        zinsen_bisher=sum((z.zins for z in zahlungen if z.datum <= heute), NULL),
        zinsen_rest=sum((z.zins for z in zahlungen if z.datum > heute), NULL),
        zinsen_jahr=sum((z.zins for z in zahlungen if z.datum[:4] == jahr), NULL),
        tilgung_jahr=sum((z.tilgung for z in zeilen if z.datum[:4] == jahr and z.art in ("zahlung", "sondertilgung")),
                         NULL),
        stand_zinsbindung=stand_am(zeilen, zinsbindung) if zinsbindung else None,
        rate=rate,
        zinssatz=satz,
        ausgezahlt=sum((z.betrag for z in zeilen if z.art == "auszahlung" and z.datum <= heute), NULL),
        berechnet_ab=basis[-1].datum if gerechnet else None,
    )


def jahresuebersicht(zeilen: list[Zeile]) -> list[dict]:
    """Je Kalenderjahr: Zinsen, Tilgung (mit Sondertilgungen), Zahlungen und Stand am Jahresende."""
    jahre: dict[str, dict] = {}
    for z in zeilen:
        j = jahre.setdefault(z.datum[:4], {"jahr": z.datum[:4], "zins": NULL, "tilgung": NULL, "zahlung": NULL,
                                            "auszahlung": NULL, "stand": NULL})
        if z.art in ("zahlung", "zinsen"):
            j["zins"] += z.zins
            j["tilgung"] += z.tilgung
            j["zahlung"] += z.zahlung
        elif z.art == "sondertilgung":
            j["tilgung"] += z.tilgung
            j["zahlung"] += z.zahlung
        elif z.art == "auszahlung":
            j["auszahlung"] += z.betrag
        j["stand"] = max(z.stand, NULL)
    return list(jahre.values())


def monatsweise(zeilen: list[Zeile]) -> list[tuple[str, Decimal, Decimal, Decimal]]:
    """[(Zahltag, Stand, Zinsanteil, Tilgungsanteil)] der Zahlungen, für die Diagramme."""
    return [(z.datum, max(z.stand, NULL), z.zins, z.tilgung) for z in zeilen if z.art in ("zahlung", "zinsen")]


def gestern(tag: str) -> str:
    return (date.fromisoformat(tag) - timedelta(days=1)).isoformat()
