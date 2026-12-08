"""Start im Container: Waitress auf dem Ingress-Port, optional der tägliche Kursabruf."""

import logging

from waitress import serve

from . import create_app, installieren, kurse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

if __name__ == "__main__":
    app = create_app()
    try:
        installieren.benachrichtigen(installieren.installieren(app.config["API_SCHLUESSEL"]))
    except OSError:
        logging.exception("Integration für die MCP-Werkzeuge konnte nicht installiert werden")
    if app.config["KURSABRUF"]:
        kurse.zeitplan_starten(app.config["KURSABRUF_STUNDEN"])
        logging.info("Kursabruf alle %s Stunden aktiv", app.config["KURSABRUF_STUNDEN"])
    serve(app, host="0.0.0.0", port=8099, threads=4, ident="vermoegen")
