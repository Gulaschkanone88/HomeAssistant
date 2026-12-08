"""CSV-Exporte von Banken und Brokern lesen und über eine Spaltenzuordnung übernehmen.

Die Exporte unterscheiden sich je Bank: Vorspann-Zeilen vor der Kopfzeile, Semikolon oder Komma,
UTF-8 oder Windows-1252, Betrag in einer Spalte oder getrennt nach Soll und Haben. Deshalb erkennt
das Modul nur Trennzeichen, Kodierung und Kopfzeile selbst und lässt die Person die Spalten zuordnen.
Die Zuordnung wird je Konto bzw. Depot als Vorlage gespeichert.
"""

import csv
import hashlib
import io
from dataclasses import dataclass, field

from .geld import Eingabefehler, NULL, datum, text_aus, zahl

MAX_GROESSE = 5 * 1024 * 1024

KOPF_HINWEISE = (
    "datum", "buchung", "valuta", "betrag", "umsatz", "verwendungszweck", "date", "amount",
    "isin", "stück", "stueck", "anzahl", "kurs", "wertpapier", "soll", "haben", "empfänger",
)

FELDER_KONTO = {
    "datum": ("Buchungsdatum", True),
    "betrag": ("Betrag (mit Vorzeichen)", False),
    "soll": ("Soll / Ausgang (statt Betrag)", False),
    "haben": ("Haben / Eingang (statt Betrag)", False),
    "text": ("Verwendungszweck", False),
    "text2": ("Buchungstext (wird vorangestellt)", False),
    "gegenpartei": ("Empfänger / Auftraggeber", False),
}

FELDER_DEPOT = {
    "datum": ("Datum", True),
    "art": ("Art der Transaktion", True),
    "isin": ("ISIN", True),
    "name": ("Wertpapiername", False),
    "stueck": ("Stück", False),
    "kurs": ("Kurs je Stück", False),
    "betrag": ("Betrag / Kurswert", False),
    "gebuehren": ("Gebühren", False),
    "steuern": ("Steuern", False),
}

ART_SCHLUESSELWOERTER = (
    ("einlieferung", ("einlieferung", "depotübertrag ein", "übertrag ein", "transfer in")),
    ("auslieferung", ("auslieferung", "depotübertrag aus", "übertrag aus", "transfer out")),
    ("dividende", ("dividende", "ausschüttung", "ertrag", "zins", "dividend", "distribution")),
    ("verkauf", ("verkauf", "sell", "veräußerung")),
    ("kauf", ("kauf", "sparplan", "buy", "erwerb")),
)


@dataclass
class Datei:
    zeilen: list[list[str]]
    trennzeichen: str
    kodierung: str
    kopfzeile: int

    @property
    def spalten(self) -> list[str]:
        kopf = self.zeilen[self.kopfzeile] if self.zeilen else []
        return [s.strip() or f"Spalte {i + 1}" for i, s in enumerate(kopf)]

    @property
    def daten(self) -> list[list[str]]:
        breite = len(self.spalten)
        return [z + [""] * (breite - len(z)) for z in self.zeilen[self.kopfzeile + 1:] if any(c.strip() for c in z)]


def dekodieren(roh: bytes) -> tuple[str, str]:
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            return roh.decode(kodierung), kodierung
        except UnicodeDecodeError:
            continue
    return roh.decode("latin-1"), "latin-1"


def lesen(roh: bytes, kopfzeile: int | None = None) -> Datei:
    if len(roh) > MAX_GROESSE:
        raise Eingabefehler("Die Datei ist größer als 5 MB.")
    text, kodierung = dekodieren(roh)
    probe = text[:20000]
    trennzeichen = max((";", ",", "\t"), key=probe.count)
    zeilen = list(csv.reader(io.StringIO(text), delimiter=trennzeichen))
    if not zeilen:
        raise Eingabefehler("Die Datei enthält keine Zeilen.")
    if kopfzeile is None:
        kopfzeile = kopfzeile_finden(zeilen)
    kopfzeile = max(0, min(kopfzeile, len(zeilen) - 1))
    return Datei(zeilen, trennzeichen, kodierung, kopfzeile)


def kopfzeile_finden(zeilen: list[list[str]]) -> int:
    breite = max(len(z) for z in zeilen[:200])
    for i, z in enumerate(zeilen[:60]):
        gefuellt = [c.strip().lower() for c in z if c.strip()]
        treffer = sum(any(h in c for h in KOPF_HINWEISE) for c in gefuellt)
        if len(gefuellt) >= 3 and treffer >= 2 and len(z) >= breite * 0.6:
            return i
    for i, z in enumerate(zeilen[:60]):
        if len([c for c in z if c.strip()]) >= max(3, breite * 0.6):
            return i
    return 0


def vorschlag(spalten: list[str], felder: dict) -> dict:
    """Errät eine Zuordnung aus den Spaltennamen. Die Person prüft sie vor dem Import."""
    muster = {
        "datum": ("buchungstag", "buchungsdatum", "datum", "date"),
        "betrag": ("betrag", "umsatz", "amount", "kurswert"),
        "soll": ("soll", "ausgang", "lastschrift"),
        "haben": ("haben", "eingang", "gutschrift"),
        "text": ("verwendungszweck", "zweck", "beschreibung", "description"),
        "text2": ("buchungstext", "umsatzart", "vorgang"),
        "gegenpartei": ("empfänger", "auftraggeber", "zahlungspflichtige", "name", "begünstigter", "payee"),
        "art": ("transaktion", "geschäftsart", "art", "typ", "type"),
        "isin": ("isin",),
        "name": ("wertpapier", "bezeichnung", "name"),
        "stueck": ("stück", "stueck", "anzahl", "menge", "shares", "quantity"),
        "kurs": ("kurs", "preis", "price"),
        "gebuehren": ("gebühr", "provision", "entgelt", "fee"),
        "steuern": ("steuer", "tax"),
    }
    klein = [s.lower() for s in spalten]
    ergebnis, vergeben = {}, set()
    for feld in felder:
        for wort in muster.get(feld, ()):
            for i, s in enumerate(klein):
                if i not in vergeben and wort in s:
                    ergebnis[feld] = i
                    vergeben.add(i)
                    break
            if feld in ergebnis:
                break
    if "betrag" in ergebnis and ("soll" in ergebnis or "haben" in ergebnis):
        if not ("soll" in ergebnis and "haben" in ergebnis):
            ergebnis.pop("soll", None)
            ergebnis.pop("haben", None)
    return ergebnis


def _zelle(zeile, zuordnung, feld) -> str:
    i = zuordnung.get(feld)
    if i is None or i >= len(zeile):
        return ""
    return zeile[i].strip()


@dataclass
class Ergebnis:
    saetze: list[dict] = field(default_factory=list)
    fehler: list[str] = field(default_factory=list)


def _hashes_vergeben(saetze, schluessel) -> None:
    """Gleiche Sätze in einer Datei (zwei gleiche Abbuchungen am selben Tag) bekommen eine laufende Nummer,
    damit sie beide importiert werden, ein erneuter Import derselben Datei aber nichts doppelt anlegt."""
    gesehen: dict[str, int] = {}
    for s in saetze:
        basis = "|".join(str(s[k]) for k in schluessel)
        n = gesehen.get(basis, 0)
        gesehen[basis] = n + 1
        s["hash"] = hashlib.sha256(f"{basis}|{n}".encode()).hexdigest()[:32]


def umsaetze(datei: Datei, zuordnung: dict) -> Ergebnis:
    erg = Ergebnis()
    if "datum" not in zuordnung:
        erg.fehler.append("Die Spalte für das Datum ist nicht zugeordnet.")
        return erg
    if "betrag" not in zuordnung and not ("soll" in zuordnung or "haben" in zuordnung):
        erg.fehler.append("Ordne entweder den Betrag oder Soll und Haben zu.")
        return erg
    for nr, zeile in enumerate(datei.daten, start=datei.kopfzeile + 2):
        try:
            d = datum(_zelle(zeile, zuordnung, "datum"))
            if "betrag" in zuordnung:
                betrag = zahl(_zelle(zeile, zuordnung, "betrag"))
            else:
                soll = abs(zahl(_zelle(zeile, zuordnung, "soll"), leer_ist_null=True))
                haben = abs(zahl(_zelle(zeile, zuordnung, "haben"), leer_ist_null=True))
                betrag = haben - soll
        except Eingabefehler as e:
            erg.fehler.append(f"Zeile {nr}: {e}")
            continue
        text = " – ".join(t for t in (_zelle(zeile, zuordnung, "text2"), _zelle(zeile, zuordnung, "text")) if t)
        erg.saetze.append({
            "datum": d,
            "betrag": text_aus(betrag),
            "text": text[:500],
            "gegenpartei": _zelle(zeile, zuordnung, "gegenpartei")[:200],
        })
    _hashes_vergeben(erg.saetze, ("datum", "betrag", "text", "gegenpartei"))
    return erg


def art_erkennen(text: str) -> str | None:
    t = text.lower()
    for art, woerter in ART_SCHLUESSELWOERTER:
        if any(w in t for w in woerter):
            return art
    return None


def transaktionen(datei: Datei, zuordnung: dict) -> Ergebnis:
    erg = Ergebnis()
    for pflicht in ("datum", "art", "isin"):
        if pflicht not in zuordnung:
            erg.fehler.append(f"Die Spalte „{FELDER_DEPOT[pflicht][0]}“ ist nicht zugeordnet.")
    if erg.fehler:
        return erg
    for nr, zeile in enumerate(datei.daten, start=datei.kopfzeile + 2):
        roh_art = _zelle(zeile, zuordnung, "art")
        art = art_erkennen(roh_art)
        if art is None:
            erg.fehler.append(f"Zeile {nr}: Art „{roh_art}“ unbekannt, übersprungen.")
            continue
        isin = _zelle(zeile, zuordnung, "isin").upper().replace(" ", "")
        if len(isin) != 12:
            erg.fehler.append(f"Zeile {nr}: keine gültige ISIN „{isin}“.")
            continue
        try:
            werte = {f: abs(zahl(_zelle(zeile, zuordnung, f), leer_ist_null=True))
                     for f in ("stueck", "kurs", "betrag", "gebuehren", "steuern")}
            d = datum(_zelle(zeile, zuordnung, "datum"))
        except Eingabefehler as e:
            erg.fehler.append(f"Zeile {nr}: {e}")
            continue
        if art in ("kauf", "verkauf", "einlieferung", "auslieferung") and werte["stueck"] == NULL:
            erg.fehler.append(f"Zeile {nr}: {art} ohne Stückzahl.")
            continue
        if art != "dividende" and werte["kurs"] == NULL and werte["stueck"]:
            werte["kurs"] = werte["betrag"] / werte["stueck"]
        erg.saetze.append({
            "datum": d, "art": art, "isin": isin, "name": _zelle(zeile, zuordnung, "name")[:200] or isin,
            **{k: text_aus(v) for k, v in werte.items()},
        })
    _hashes_vergeben(erg.saetze, ("datum", "art", "isin", "stueck", "betrag", "kurs"))
    return erg
