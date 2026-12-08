"""Vermögen: Home-Assistant-Add-on mit Weboberfläche über Ingress."""

import hmac
import hashlib
import ipaddress
import json
import os
import re
import secrets

from flask import Flask, abort, g, request

from . import db, geld

__version__ = "2026.50.3"

BENUTZER_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def optionen() -> dict:
    pfad = db.datenverzeichnis() / "options.json"
    try:
        return json.loads(pfad.read_text())
    except (OSError, ValueError):
        return {}


def _geheimnis() -> bytes:
    pfad = db.datenverzeichnis() / "geheimnis"
    if not pfad.exists():
        pfad.write_bytes(secrets.token_bytes(32))
        pfad.chmod(0o600)
    return pfad.read_bytes()


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        ERLAUBTE_IP=os.environ.get("VERMOEGEN_ERLAUBTE_IP", ""),
        DB_PFAD=None,
    )
    einstellungen = optionen()
    app.config["KURSABRUF"] = bool(einstellungen.get("kursabruf", False))
    app.config["KURSABRUF_STUNDEN"] = int(einstellungen.get("kursabruf_stunden", 4))
    if test_config:
        app.config.update(test_config)
    geheimnis = _geheimnis()
    app.config["CSRF"] = hmac.new(geheimnis, b"csrf", hashlib.sha256).hexdigest()
    app.secret_key = hmac.new(geheimnis, b"sitzung", hashlib.sha256).digest()
    app.config.setdefault("API_SCHLUESSEL", hmac.new(geheimnis, b"api", hashlib.sha256).hexdigest())
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_NAME="vermoegen_meldungen")

    con = db.verbinden(app.config["DB_PFAD"])
    db.einrichten(con)
    con.close()

    @app.before_request
    def pruefen():
        if request.path.startswith("/api/"):
            return None  # eigene Prüfung mit Schlüssel in schnittstelle.py
        erlaubt = app.config["ERLAUBTE_IP"]
        if erlaubt:
            try:
                if ipaddress.ip_address(request.remote_addr or "") != ipaddress.ip_address(erlaubt):
                    abort(403)
            except ValueError:
                abort(403)
        # Der Supervisor entfernt X-Remote-User-* aus der Anfrage des Browsers und setzt sie selbst aus der
        # HA-Sitzung; die IP-Prüfung oben stellt sicher, dass die Anfrage über ihn kam.
        g.benutzer = request.headers.get("X-Remote-User-Id", "").strip()
        if not BENUTZER_ID.match(g.benutzer):
            abort(403, "Kein Home-Assistant-Benutzer übermittelt. Das Add-on bitte über die Seitenleiste öffnen.")
        g.benutzer_name = (request.headers.get("X-Remote-User-Display-Name")
                           or request.headers.get("X-Remote-User-Name") or "")[:100]
        g.ist_admin = "system-admin" in request.headers.get("X-Remote-User-Groups", "").split(",")
        if request.method == "POST":
            token = request.form.get("csrf", "")
            if not hmac.compare_digest(token, app.config["CSRF"]):
                abort(400, "Formular abgelaufen oder ungültig. Seite neu laden und erneut senden.")

    @app.after_request
    def kopfzeilen(antwort):
        antwort.headers["X-Content-Type-Options"] = "nosniff"
        antwort.headers["Referrer-Policy"] = "no-referrer"
        antwort.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "script-src 'self'; form-action 'self'; frame-ancestors 'self'"
        )
        antwort.headers["Cache-Control"] = "no-store"
        return antwort

    @app.teardown_appcontext
    def schliessen(_fehler):
        con = g.pop("con", None)
        if con is not None:
            con.close()

    app.jinja_env.filters.update(
        euro=geld.euro, dez=lambda w: geld.zahl(w, leer_ist_null=True), stueck=geld.stueck, prozent=geld.prozent, datum=geld.datum_de, eingabe=geld.eingabe_zahl,
    )
    from .berechnung import ZEITRAEUME
    app.jinja_env.globals.update(version=__version__, csrf=app.config["CSRF"], zeitraeume=ZEITRAEUME)

    @app.context_processor
    def vorlagen_werte():
        return {"basis": request.headers.get("X-Ingress-Path", "").rstrip("/") + "/", "csrf": app.config["CSRF"],
                "benutzer_name": g.get("benutzer_name", "")}

    from .schnittstelle import api
    from .views import bp
    app.register_blueprint(bp)
    app.register_blueprint(api)
    return app
