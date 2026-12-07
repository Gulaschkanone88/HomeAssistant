"""Regelmäßiger Kursabruf über die öffentlichen Schnittstellen von Yahoo Finance.

Die Schnittstellen sind inoffiziell und nicht dokumentiert; sie können sich ohne Ankündigung ändern
oder Anfragen sperren. Fehler werden je Wertpapier gespeichert und angezeigt, und Kurse lassen sich
jederzeit von Hand eintragen. Übernommen werden nur Kurse in EUR, weil das Add-on keine
Währungsumrechnung kennt. Von Hand eingetragene Kurse überschreibt der Abruf nie.

Das Symbol eines Wertpapiers sucht der Abruf selbst: Die Suche nach der ISIN liefert oft nur den
Heimatmarkt (London, New York). Dann wird mit dem dort gefundenen vollen Namen nach einem
Euro-Handelsplatz gesucht und ein Treffer nur übernommen, wenn sein voller Name gleich ist.
"""

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from .db import verbinden
from .geld import text_aus, zahl

log = logging.getLogger(__name__)

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={zeitraum}&interval=1d"
SUCHE = "https://query1.finance.yahoo.com/v1/finance/search?q={q}&quotesCount=15&newsCount=0"
KENNUNG = "Mozilla/5.0 (compatible; ha-vermoegen)"
# Euro-Handelsplätze in der Reihenfolge, in der sie gewählt werden
BOERSEN = ("GER", "FRA", "STU", "MUN", "BER", "DUS", "HAM", "AMS", "PAR", "MIL", "BRU", "VIE", "MCE", "HEL", "LIS", "DUB")
VERLAUF_ZEITRAUM = "5y"
MIN_ABSTAND_SEKUNDEN = 1.0

_sperre = threading.Lock()


def _json(url: str, oeffnen):
    anfrage = urllib.request.Request(url, headers={"User-Agent": KENNUNG, "Accept": "application/json"})
    try:
        with oeffnen(anfrage, timeout=20) as antwort:
            return json.loads(antwort.read(5_000_000))
    except Exception as e:  # Netzfehler, HTTP-Fehler, kaputtes JSON
        raise ValueError(f"Abruf fehlgeschlagen: {e}") from None


def verlauf(symbol: str, zeitraum: str = "1mo", oeffnen=urllib.request.urlopen) -> tuple[dict, list]:
    """Tagesschlusskurse und Metadaten. Gibt (meta, [(datum, kurs), ...]) zurück, nur in EUR."""
    daten = _json(CHART.format(symbol=urllib.parse.quote(symbol, safe=""), zeitraum=zeitraum), oeffnen)
    try:
        ergebnis = daten["chart"]["result"][0]
        meta = ergebnis["meta"]
    except (KeyError, IndexError, TypeError):
        fehler = (daten.get("chart") or {}).get("error") if isinstance(daten, dict) else None
        beschreibung = fehler.get("description") if isinstance(fehler, dict) else None
        raise ValueError("Kein Kurs in der Antwort" + (f": {beschreibung}" if beschreibung else "")) from None
    if meta.get("currency") != "EUR":
        raise ValueError(f"{symbol} notiert in {meta.get('currency') or 'unbekannter Währung'}, nur EUR wird "
                         "übernommen. Symbol eines Euro-Handelsplatzes eintragen, z. B. mit Endung .DE")
    tz_versatz = meta.get("gmtoffset") or 0
    kurse: dict[str, object] = {}
    zeiten = ergebnis.get("timestamp") or []
    schluss = ((ergebnis.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    for zeit, kurs in zip(zeiten, schluss):
        if kurs is not None and kurs > 0:
            kurse[_tag(zeit, tz_versatz)] = kurs
    if meta.get("regularMarketPrice") and meta.get("regularMarketTime"):
        kurse[_tag(meta["regularMarketTime"], tz_versatz)] = meta["regularMarketPrice"]
    if not kurse:
        raise ValueError("Antwort ohne Kurse")
    return meta, sorted((d, zahl(k)) for d, k in kurse.items())


def _tag(zeit: int, versatz: int) -> str:
    return datetime.fromtimestamp(zeit + versatz, tz=timezone.utc).date().isoformat()


def _suche(q: str, oeffnen) -> list[dict]:
    daten = _json(SUCHE.format(q=urllib.parse.quote(q)), oeffnen)
    return [x for x in (daten.get("quotes") or []) if isinstance(x, dict) and x.get("symbol")]


def symbol_suchen(isin: str, oeffnen=urllib.request.urlopen) -> tuple[str, str]:
    """Gibt (symbol, voller Name) eines Euro-Handelsplatzes zur ISIN zurück oder wirft ValueError.

    Kandidaten sind die Euro-Treffer der ISIN-Suche und die Euro-Treffer einer Suche nach dem vollen
    Namen (nur bei exakt gleichem Namen). Genommen wird der erste, der eine Kurshistorie in EUR hat;
    Kurzeinträge wie IE00BK5BQT80.SG liefern oft nur einen einzigen Kurs.
    """
    treffer = _suche(isin, oeffnen)
    if not treffer:
        raise ValueError("Zur ISIN kein Wertpapier bei Yahoo Finance gefunden. Symbol von Hand eintragen.")
    kandidaten = _euro_treffer(treffer)
    name = next((t.get("longname") for t in treffer if t.get("longname")), None)
    if name:
        time.sleep(MIN_ABSTAND_SEKUNDEN)
        gleich = [t for t in _suche(name, oeffnen) if (t.get("longname") or "").casefold() == name.casefold()]
        kandidaten += [t for t in _euro_treffer(gleich) if t["symbol"] not in {k["symbol"] for k in kandidaten}]
    kandidaten.sort(key=lambda t: (t["symbol"].upper().startswith(isin.upper()), BOERSEN.index(t["exchange"])))
    if not kandidaten:
        raise ValueError(f"Zur ISIN nur {treffer[0]['symbol']} gefunden, an keinem Euro-Handelsplatz. "
                         "Symbol von Hand eintragen.")
    for t in kandidaten[:5]:
        time.sleep(MIN_ABSTAND_SEKUNDEN)
        try:
            _, kurse = verlauf(t["symbol"], "1mo", oeffnen)
        except ValueError:
            continue
        if len(kurse) >= 5:
            return t["symbol"], t.get("longname") or name or t.get("shortname") or ""
    raise ValueError("Kein Euro-Handelsplatz mit Kurshistorie gefunden "
                     f"(geprüft: {', '.join(t['symbol'] for t in kandidaten[:5])}). Symbol von Hand eintragen.")


def _euro_treffer(treffer: list[dict]) -> list[dict]:
    return [t for t in treffer if t.get("exchange") in BOERSEN]


def wertpapier_abrufen(con, wp, oeffnen=urllib.request.urlopen) -> int:
    """Sucht bei Bedarf das Symbol, holt die Kurse und speichert sie. Gibt die Zahl geänderter Kurse zurück."""
    symbol = wp["symbol"]
    if not symbol:
        symbol, _ = symbol_suchen(wp["isin"], oeffnen)
        con.execute("UPDATE wertpapier SET symbol = ? WHERE id = ?", (symbol, wp["id"]))
        time.sleep(MIN_ABSTAND_SEKUNDEN)
    anzahl = con.execute("SELECT COUNT(*) FROM kurs WHERE wertpapier_id = ? AND quelle = 'abruf'",
                         (wp["id"],)).fetchone()[0]
    _, kurse = verlauf(symbol, VERLAUF_ZEITRAUM if anzahl < 20 else "1mo", oeffnen)
    vorher = con.total_changes
    con.executemany(
        "INSERT INTO kurs (wertpapier_id, datum, kurs, quelle) VALUES (?, ?, ?, 'abruf') "
        "ON CONFLICT (wertpapier_id, datum) DO UPDATE SET kurs = excluded.kurs "
        "WHERE kurs.quelle = 'abruf' AND kurs.kurs <> excluded.kurs",
        [(wp["id"], d, text_aus(k)) for d, k in kurse],
    )
    return con.total_changes - vorher


def alle_abrufen(con, oeffnen=urllib.request.urlopen, nur_id: int | None = None) -> tuple[int, int]:
    """Ruft alle Wertpapiere ab, die ein Symbol haben oder in einem Depot vorkommen."""
    with _sperre:
        ok = fehler = 0
        sql = """SELECT * FROM wertpapier w WHERE symbol <> '' OR EXISTS
                 (SELECT 1 FROM transaktion t WHERE t.wertpapier_id = w.id)"""
        werte = ()
        if nur_id is not None:
            sql, werte = "SELECT * FROM wertpapier WHERE id = ?", (nur_id,)
        for wp in con.execute(sql, werte).fetchall():
            jetzt = datetime.now().isoformat(timespec="seconds")
            try:
                wertpapier_abrufen(con, wp, oeffnen)
            except ValueError as e:
                con.execute("UPDATE wertpapier SET letzter_abruf_fehler = ?, letzter_abruf = ? WHERE id = ?",
                            (str(e)[:300], jetzt, wp["id"]))
                fehler += 1
            else:
                con.execute("UPDATE wertpapier SET letzter_abruf_fehler = '', letzter_abruf = ? WHERE id = ?",
                            (jetzt, wp["id"]))
                ok += 1
            con.commit()
            time.sleep(MIN_ABSTAND_SEKUNDEN)
        if nur_id is None:
            con.execute("INSERT INTO einstellung (schluessel, wert) VALUES ('letzter_kursabruf', ?) "
                        "ON CONFLICT (schluessel) DO UPDATE SET wert = excluded.wert",
                        (datetime.now().isoformat(timespec="seconds"),))
            con.commit()
        return ok, fehler


def im_hintergrund(db_pfad, wertpapier_id: int) -> None:
    """Holt die Kurse eines neu angelegten Wertpapiers, ohne die Seite warten zu lassen."""

    def lauf():
        con = verbinden(db_pfad)
        try:
            alle_abrufen(con, nur_id=wertpapier_id)
        except Exception:
            log.exception("Kursabruf für Wertpapier %s abgebrochen", wertpapier_id)
        finally:
            con.close()

    threading.Thread(target=lauf, name=f"kurs-{wertpapier_id}", daemon=True).start()


def zeitplan_starten(stunden: int, db_pfad=None) -> threading.Thread:
    """Ruft alle `stunden` Stunden ab, nach einem Neustart sofort, wenn der letzte Abruf länger her ist."""
    abstand = max(1, int(stunden)) * 3600

    def schleife():
        while True:
            try:
                con = verbinden(db_pfad)
                zeile = con.execute("SELECT wert FROM einstellung WHERE schluessel = 'letzter_kursabruf'").fetchone()
                zuletzt = datetime.fromisoformat(zeile[0]).timestamp() if zeile else 0
                if time.time() - zuletzt >= abstand - 60:
                    ok, fehler = alle_abrufen(con)
                    log.info("Kursabruf: %s Wertpapiere aktualisiert, %s mit Fehler", ok, fehler)
                con.close()
            except Exception:
                log.exception("Kursabruf abgebrochen")
            time.sleep(300)

    faden = threading.Thread(target=schleife, name="kursabruf", daemon=True)
    faden.start()
    return faden
