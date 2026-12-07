"""Optionaler Kursabruf über die öffentliche Chart-Schnittstelle von Yahoo Finance.

Die Schnittstelle ist inoffiziell und nicht dokumentiert; sie kann sich ohne Ankündigung ändern
oder Anfragen sperren. Deshalb ist der Abruf in den Optionen abschaltbar, Fehler werden je Wertpapier
gespeichert und angezeigt, und Kurse lassen sich jederzeit von Hand eintragen.
Übernommen werden nur Kurse in EUR, weil das Add-on keine Währungsumrechnung kennt.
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

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
KENNUNG = "Mozilla/5.0 (compatible; ha-vermoegen/0.1)"


def abrufen(symbol: str, oeffnen=urllib.request.urlopen):
    """Gibt (datum, kurs) zurück oder wirft ValueError mit einer lesbaren Meldung."""
    url = URL.format(symbol=urllib.parse.quote(symbol, safe=""))
    anfrage = urllib.request.Request(url, headers={"User-Agent": KENNUNG, "Accept": "application/json"})
    try:
        with oeffnen(anfrage, timeout=20) as antwort:
            daten = json.loads(antwort.read(2_000_000))
    except Exception as e:  # Netzfehler, HTTP-Fehler, kaputtes JSON
        raise ValueError(f"Abruf fehlgeschlagen: {e}") from None
    try:
        meta = daten["chart"]["result"][0]["meta"]
        waehrung = meta.get("currency")
        kurs = meta["regularMarketPrice"]
        zeit = meta.get("regularMarketTime")
    except (KeyError, IndexError, TypeError):
        fehler = (daten.get("chart") or {}).get("error") if isinstance(daten, dict) else None
        raise ValueError(f"Kein Kurs in der Antwort{': ' + str(fehler.get('description')) if fehler else ''}") from None
    if waehrung != "EUR":
        raise ValueError(f"Kurs in {waehrung or 'unbekannter Währung'}, nur EUR wird übernommen. "
                         "Symbol eines deutschen Handelsplatzes wählen, z. B. mit Endung .DE oder .F")
    tag = datetime.fromtimestamp(zeit, tz=timezone.utc).date().isoformat() if zeit else None
    if not tag:
        raise ValueError("Antwort ohne Zeitpunkt")
    return tag, zahl(kurs)


def alle_abrufen(con, oeffnen=urllib.request.urlopen) -> tuple[int, int]:
    ok = fehler = 0
    for wp in con.execute("SELECT id, symbol FROM wertpapier WHERE symbol <> ''").fetchall():
        try:
            tag, kurs = abrufen(wp["symbol"], oeffnen)
        except ValueError as e:
            con.execute("UPDATE wertpapier SET letzter_abruf_fehler = ? WHERE id = ?", (str(e)[:300], wp["id"]))
            fehler += 1
        else:
            con.execute(
                "INSERT INTO kurs (wertpapier_id, datum, kurs, quelle) VALUES (?, ?, ?, 'abruf') "
                "ON CONFLICT (wertpapier_id, datum) DO UPDATE SET kurs = excluded.kurs, quelle = 'abruf' "
                "WHERE kurs.quelle = 'abruf'",
                (wp["id"], tag, text_aus(kurs)),
            )
            con.execute("UPDATE wertpapier SET letzter_abruf_fehler = '' WHERE id = ?", (wp["id"],))
            ok += 1
        con.commit()
        time.sleep(1)
    return ok, fehler


def zeitplan_starten(uhrzeit: str) -> threading.Thread:
    """Ruft einmal täglich zur eingestellten Ortszeit ab (Zeitzone des Containers)."""

    def schleife():
        zuletzt = None
        while True:
            jetzt = datetime.now()
            if jetzt.strftime("%H:%M") >= uhrzeit and zuletzt != jetzt.date():
                zuletzt = jetzt.date()
                try:
                    con = verbinden()
                    ok, fehler = alle_abrufen(con)
                    con.close()
                    log.info("Kursabruf: %s übernommen, %s Fehler", ok, fehler)
                except Exception:
                    log.exception("Kursabruf abgebrochen")
            time.sleep(60)

    faden = threading.Thread(target=schleife, name="kursabruf", daemon=True)
    faden.start()
    return faden
