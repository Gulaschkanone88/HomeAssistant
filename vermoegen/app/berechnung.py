"""Salden, Depotbestände und Nettovermögen zu einem Stichtag."""

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .geld import NULL, zahl


def heute() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- Konten

def konto_saldo(con, konto, stichtag: str) -> Decimal | None:
    """Anfangssaldo gilt als Stand am Ende des Anfangsdatums; danach zählen die Umsätze.

    Vor dem Anfangsdatum ist der Saldo unbekannt (None).
    """
    if stichtag < konto["anfangsdatum"]:
        return None
    summe = zahl(konto["anfangssaldo"])
    for (betrag,) in con.execute(
        "SELECT betrag FROM umsatz WHERE konto_id = ? AND datum > ? AND datum <= ?",
        (konto["id"], konto["anfangsdatum"], stichtag),
    ):
        summe += zahl(betrag)
    return summe


# ---------------------------------------------------------------- Depots

@dataclass
class Position:
    wertpapier_id: int
    name: str
    isin: str
    art: str
    stueck: Decimal = NULL
    einstand: Decimal = NULL
    realisiert: Decimal = NULL
    dividenden: Decimal = NULL
    gebuehren: Decimal = NULL
    steuern: Decimal = NULL
    letzter_transaktionskurs: Decimal | None = None
    kurs: Decimal | None = None
    kursdatum: str | None = None
    kurs_aus_transaktion: bool = False
    warnungen: list = field(default_factory=list)

    @property
    def marktwert(self) -> Decimal:
        return self.stueck * self.kurs if self.kurs is not None else self.einstand

    @property
    def unrealisiert(self) -> Decimal:
        return self.marktwert - self.einstand

    @property
    def unrealisiert_prozent(self) -> Decimal | None:
        if self.einstand == 0:
            return None
        return self.unrealisiert / self.einstand * 100

    @property
    def offen(self) -> bool:
        return self.stueck != 0


def letzter_kurs(con, wertpapier_id: int, stichtag: str):
    zeile = con.execute(
        "SELECT kurs, datum FROM kurs WHERE wertpapier_id = ? AND datum <= ? ORDER BY datum DESC LIMIT 1",
        (wertpapier_id, stichtag),
    ).fetchone()
    return (zahl(zeile["kurs"]), zeile["datum"]) if zeile else (None, None)


def position_fortschreiben(p: Position, t) -> None:
    """Durchschnittskostenmethode: Verkäufe mindern den Einstand anteilig."""
    art = t["art"]
    stueck = zahl(t["stueck"])
    kurs = zahl(t["kurs"])
    betrag = zahl(t["betrag"])
    gebuehren = zahl(t["gebuehren"])
    steuern = zahl(t["steuern"])
    p.gebuehren += gebuehren
    p.steuern += steuern
    if art in ("kauf", "einlieferung"):
        kurswert = betrag if betrag else stueck * kurs
        p.stueck += stueck
        p.einstand += kurswert + gebuehren
        if stueck:
            p.letzter_transaktionskurs = kurswert / stueck
    elif art in ("verkauf", "auslieferung"):
        if stueck > p.stueck:
            p.warnungen.append(f"{t['datum']}: mehr Stück abgegeben als im Bestand")
        anteil = (stueck / p.stueck) if p.stueck else Decimal(1)
        abgang = p.einstand * min(anteil, Decimal(1))
        p.einstand -= abgang
        p.stueck -= stueck
        if art == "verkauf":
            kurswert = betrag if betrag else stueck * kurs
            p.realisiert += kurswert - gebuehren - steuern - abgang
            if stueck:
                p.letzter_transaktionskurs = kurswert / stueck
        if p.stueck == 0:
            p.einstand = NULL
    elif art == "dividende":
        p.dividenden += betrag - gebuehren - steuern


def depot_positionen(con, depot_id: int, stichtag: str) -> list[Position]:
    positionen: dict[int, Position] = {}
    for t in con.execute(
        """SELECT t.*, w.name, w.isin, w.art AS wp_art FROM transaktion t
           JOIN wertpapier w ON w.id = t.wertpapier_id
           WHERE t.depot_id = ? AND t.datum <= ?
           ORDER BY t.datum, CASE t.art WHEN 'kauf' THEN 0 WHEN 'einlieferung' THEN 0 ELSE 1 END, t.id""",
        (depot_id, stichtag),
    ):
        p = positionen.get(t["wertpapier_id"])
        if p is None:
            p = positionen[t["wertpapier_id"]] = Position(t["wertpapier_id"], t["name"], t["isin"], t["wp_art"])
        position_fortschreiben(p, t)
    for p in positionen.values():
        p.kurs, p.kursdatum = letzter_kurs(con, p.wertpapier_id, stichtag)
        if p.kurs is None and p.letzter_transaktionskurs is not None:
            p.kurs, p.kurs_aus_transaktion = p.letzter_transaktionskurs, True
    return sorted(positionen.values(), key=lambda p: (not p.offen, -p.marktwert, p.name))


def depot_wert(con, depot_id: int, stichtag: str) -> Decimal:
    return sum((p.marktwert for p in depot_positionen(con, depot_id, stichtag) if p.offen), NULL)


# ---------------------------------------------------------------- Sachwerte und Schulden

def sachwert_wert(con, sachwert_id: int, stichtag: str) -> Decimal:
    zeile = con.execute(
        "SELECT wert FROM bewertung WHERE sachwert_id = ? AND datum <= ? ORDER BY datum DESC, id DESC LIMIT 1",
        (sachwert_id, stichtag),
    ).fetchone()
    return zahl(zeile["wert"]) if zeile else NULL


def schuld_stand(con, schuld, stichtag: str) -> Decimal:
    if stichtag < schuld["beginn"]:
        return NULL
    zeile = con.execute(
        "SELECT betrag FROM restschuld WHERE schuld_id = ? AND datum <= ? ORDER BY datum DESC, id DESC LIMIT 1",
        (schuld["id"], stichtag),
    ).fetchone()
    return zahl(zeile["betrag"]) if zeile else zahl(schuld["ursprungsbetrag"])


# ---------------------------------------------------------------- Gesamt

@dataclass
class Vermoegen:
    stichtag: str
    konten: list = field(default_factory=list)
    depots: list = field(default_factory=list)
    sachwerte: list = field(default_factory=list)
    schulden: list = field(default_factory=list)

    @staticmethod
    def _summe(liste):
        return sum((wert for _, wert in liste), NULL)

    @property
    def summe_konten(self):
        return self._summe(self.konten)

    @property
    def summe_depots(self):
        return self._summe(self.depots)

    @property
    def summe_sachwerte(self):
        return self._summe(self.sachwerte)

    @property
    def summe_schulden(self):
        return self._summe(self.schulden)

    @property
    def brutto(self):
        return self.summe_konten + self.summe_depots + self.summe_sachwerte

    @property
    def netto(self):
        return self.brutto - self.summe_schulden


def vermoegen(con, stichtag: str | None = None, *, nur_aktive=True) -> Vermoegen:
    stichtag = stichtag or heute()
    v = Vermoegen(stichtag)
    filter_aktiv = " WHERE aktiv = 1" if nur_aktive else ""
    for k in con.execute(f"SELECT * FROM konto{filter_aktiv} ORDER BY name"):
        saldo = konto_saldo(con, k, stichtag)
        if saldo is not None:
            v.konten.append((k, saldo))
    for d in con.execute(f"SELECT * FROM depot{filter_aktiv} ORDER BY name"):
        v.depots.append((d, depot_wert(con, d["id"], stichtag)))
    for s in con.execute(f"SELECT * FROM sachwert{filter_aktiv} ORDER BY name"):
        v.sachwerte.append((s, sachwert_wert(con, s["id"], stichtag)))
    for s in con.execute(f"SELECT * FROM schuld{filter_aktiv} ORDER BY name"):
        v.schulden.append((s, schuld_stand(con, s, stichtag)))
    return v


def monatsenden(bis: str, monate: int) -> list[str]:
    j, m = int(bis[:4]), int(bis[5:7])
    ergebnis = []
    for _ in range(monate):
        m -= 1
        if m == 0:
            j, m = j - 1, 12
        ergebnis.append(f"{j:04d}-{m:02d}-{calendar.monthrange(j, m)[1]:02d}")
    return list(reversed(ergebnis))


def verlauf(con, monate: int = 24, bis: str | None = None) -> list[tuple[str, Decimal]]:
    """Nettovermögen an den letzten Monatsenden und heute.

    Nicht aktive Posten zählen mit, sonst würde ein aufgelöstes Konto die Vergangenheit verfälschen.
    Der Verlauf beginnt beim frühesten Datum, zu dem es überhaupt Angaben gibt.
    """
    bis = bis or heute()
    frueheste = [
        r[0]
        for r in con.execute(
            """SELECT MIN(anfangsdatum) FROM konto UNION ALL SELECT MIN(datum) FROM transaktion
               UNION ALL SELECT MIN(datum) FROM bewertung UNION ALL SELECT MIN(beginn) FROM schuld"""
        )
        if r[0]
    ]
    if not frueheste:
        return []
    start = min(frueheste)
    punkte = [d for d in monatsenden(bis, monate) if d >= start] + [bis]
    return [(d, vermoegen(con, d, nur_aktive=False).netto) for d in punkte]
