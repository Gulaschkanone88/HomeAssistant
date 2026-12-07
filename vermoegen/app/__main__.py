"""Start im Container: Waitress auf dem Ingress-Port, optional der tägliche Kursabruf."""

import logging

from waitress import serve

from . import create_app, kurse, optionen

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

if __name__ == "__main__":
    app = create_app()
    einstellungen = optionen()
    if einstellungen.get("kursabruf"):
        kurse.zeitplan_starten(einstellungen.get("kursabruf_uhrzeit", "22:15"))
        logging.info("Täglicher Kursabruf um %s aktiv", einstellungen.get("kursabruf_uhrzeit", "22:15"))
    serve(app, host="0.0.0.0", port=8099, threads=4, ident="vermoegen")
