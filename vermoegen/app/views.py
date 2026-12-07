"""Seiten der Weboberfläche."""

import json
import re
import secrets
import sqlite3
import time
from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request

from . import berechnung as b
from . import csvimport, db, diagramm, kurse
from .geld import Eingabefehler, NULL, datum, euro, text_aus, zahl

bp = Blueprint("vermoegen", __name__)

KONTOARTEN = {"giro": "Girokonto", "tagesgeld": "Tagesgeld", "festgeld": "Festgeld",
              "kreditkarte": "Kreditkarte", "bar": "Bargeld", "sonstiges": "Sonstiges"}
WERTPAPIERARTEN = {"aktie": "Aktie", "etf": "ETF", "fonds": "Fonds", "anleihe": "Anleihe",
                   "zertifikat": "Zertifikat", "sonstiges": "Sonstiges"}
TRANSAKTIONSARTEN = {"kauf": "Kauf", "verkauf": "Verkauf", "dividende": "Dividende / Ausschüttung",
                     "einlieferung": "Einlieferung", "auslieferung": "Auslieferung"}
SACHWERTKATEGORIEN = {"immobilie": "Immobilie", "fahrzeug": "Fahrzeug", "edelmetall": "Edelmetall",
                      "sammlung": "Sammlung", "beteiligung": "Beteiligung", "forderung": "Forderung",
                      "sonstiges": "Sonstiges"}


# ---------------------------------------------------------------- Hilfen

def con() -> sqlite3.Connection:
    if "con" not in g:
        g.con = db.verbinden(current_app.config["DB_PFAD"])
    return g.con


def weiter(pfad: str = ""):
    return redirect(request.headers.get("X-Ingress-Path", "").rstrip("/") + "/" + pfad.lstrip("/"))


def zeile_oder_404(sql: str, *werte):
    zeile = con().execute(sql, werte).fetchone()
    if zeile is None:
        abort(404)
    return zeile


def feld(name: str, maximal: int = 500) -> str:
    return (request.form.get(name) or "").strip()[:maximal]


def formular_lesen(felder: list[dict]) -> dict:
    """Liest die Felder einer Formularbeschreibung und wirft Eingabefehler mit lesbarer Meldung."""
    werte = {}
    for f in felder:
        roh = feld(f["name"], 2000 if f["typ"] == "textarea" else 300)
        try:
            if f["typ"] == "checkbox":
                werte[f["name"]] = 1 if request.form.get(f["name"]) else 0
                continue
            if not roh:
                if f.get("pflicht"):
                    raise Eingabefehler("Pflichtfeld")
                werte[f["name"]] = f.get("leer", "")
                continue
            if f["typ"] == "zahl":
                werte[f["name"]] = text_aus(zahl(roh))
            elif f["typ"] == "date":
                werte[f["name"]] = datum(roh)
            elif f["typ"] == "select":
                if roh not in f["optionen"]:
                    raise Eingabefehler("ungültige Auswahl")
                werte[f["name"]] = roh
            else:
                werte[f["name"]] = roh
        except Eingabefehler as e:
            raise Eingabefehler(f"{f['label']}: {e}") from None
    return werte


def formular(felder: list[dict], zeile=None) -> list[dict]:
    """Felder mit aktuellen Werten (aus dem abgeschickten Formular oder dem Datensatz) für die Vorlage."""
    ergebnis = []
    for f in felder:
        f = dict(f)
        if request.method == "POST":
            f["wert"] = request.form.get(f["name"], "")
            if f["typ"] == "checkbox":
                f["wert"] = bool(request.form.get(f["name"]))
        elif zeile is not None:
            f["wert"] = zeile[f["name"]]
            if f["typ"] == "zahl":
                f["wert"] = zahl(f["wert"], leer_ist_null=True) if f["wert"] != "" else ""
        else:
            f["wert"] = f.get("vorgabe", "")
        ergebnis.append(f)
    return ergebnis


def speichern(tabelle: str, werte: dict, id_: int | None = None) -> int:
    spalten = list(werte)
    if id_ is None:
        cur = con().execute(
            f"INSERT INTO {tabelle} ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})",
            [werte[s] for s in spalten],
        )
        id_ = cur.lastrowid
    else:
        con().execute(
            f"UPDATE {tabelle} SET {', '.join(s + ' = ?' for s in spalten)} WHERE id = ?",
            [werte[s] for s in spalten] + [id_],
        )
    con().commit()
    return id_


def bearbeiten(tabelle, felder, titel, zurueck, id_=None, nach_speichern=None):
    zeile = zeile_oder_404(f"SELECT * FROM {tabelle} WHERE id = ?", id_) if id_ else None
    if request.method == "POST":
        try:
            werte = formular_lesen(felder)
        except Eingabefehler as e:
            flash(str(e), "fehler")
        else:
            neu = speichern(tabelle, werte, id_)
            flash("Gespeichert.", "ok")
            return weiter(nach_speichern(neu) if nach_speichern else zurueck)
    return render_template("formular.html", titel=titel, felder=formular(felder, zeile), zurueck=zurueck)


def _heute():
    return date.today().isoformat()


# ---------------------------------------------------------------- Übersicht

@bp.get("/")
def uebersicht():
    v = b.vermoegen(con())
    hinweise = []
    grenze = (date.today() - timedelta(days=7)).isoformat()
    for d, _ in v.depots:
        for p in b.depot_positionen(con(), d["id"], v.stichtag):
            if not p.offen:
                continue
            if p.kurs_aus_transaktion:
                hinweise.append(f"{p.name}: kein Kurs eingetragen, bewertet mit dem letzten Transaktionskurs.")
            elif p.kursdatum and p.kursdatum < grenze:
                hinweise.append(f"{p.name}: letzter Kurs vom {p.kursdatum[8:10]}.{p.kursdatum[5:7]}.{p.kursdatum[:4]}.")
            hinweise.extend(f"{p.name}: {w}" for w in p.warnungen)
    for wp in con().execute("SELECT name, letzter_abruf_fehler FROM wertpapier WHERE letzter_abruf_fehler <> ''"):
        hinweise.append(f"Kursabruf {wp['name']}: {wp['letzter_abruf_fehler']}")
    punkte = b.verlauf(con(), 24)
    return render_template(
        "uebersicht.html", v=v, diagramm=diagramm.linie(punkte), hinweise=sorted(set(hinweise)),
        kontoarten=KONTOARTEN, kategorien=SACHWERTKATEGORIEN,
    )


# ---------------------------------------------------------------- Konten

KONTO_FELDER = [
    {"name": "name", "label": "Name", "typ": "text", "pflicht": True},
    {"name": "art", "label": "Art", "typ": "select", "optionen": KONTOARTEN, "vorgabe": "giro"},
    {"name": "institut", "label": "Bank", "typ": "text"},
    {"name": "iban", "label": "IBAN", "typ": "text"},
    {"name": "anfangsdatum", "label": "Stand am", "typ": "date", "pflicht": True,
     "hilfe": "Ab diesem Tag führt das Add-on den Saldo. Umsätze danach werden aufaddiert."},
    {"name": "anfangssaldo", "label": "Kontostand an diesem Tag", "typ": "zahl", "leer": "0",
     "hilfe": "Stand am Ende des Tages, bei Kreditkarten negativ."},
    {"name": "notiz", "label": "Notiz", "typ": "textarea"},
    {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
]


@bp.get("/konten")
def konten():
    zeilen = []
    for k in con().execute("SELECT * FROM konto ORDER BY aktiv DESC, name"):
        zeilen.append((k, b.konto_saldo(con(), k, _heute())))
    summe = sum((s for k, s in zeilen if s is not None and k["aktiv"]), NULL)
    return render_template("konten.html", konten=zeilen, summe=summe, kontoarten=KONTOARTEN)


@bp.route("/konten/neu", methods=["GET", "POST"])
def konto_neu():
    return bearbeiten("konto", KONTO_FELDER, "Neues Konto", "konten", nach_speichern=lambda i: f"konten/{i}")


@bp.route("/konten/<int:id_>/bearbeiten", methods=["GET", "POST"])
def konto_bearbeiten(id_):
    return bearbeiten("konto", KONTO_FELDER, "Konto bearbeiten", f"konten/{id_}", id_)


@bp.get("/konten/<int:id_>")
def konto(id_):
    k = zeile_oder_404("SELECT * FROM konto WHERE id = ?", id_)
    alle = con().execute("SELECT * FROM umsatz WHERE konto_id = ? ORDER BY datum, id", (id_,)).fetchall()
    jahre = sorted({u["datum"][:4] for u in alle}, reverse=True)
    jahr = request.args.get("jahr") or (jahre[0] if jahre else str(date.today().year))
    laufend = zahl(k["anfangssaldo"])
    liste = []
    for u in alle:
        zaehlt = u["datum"] > k["anfangsdatum"]
        if zaehlt:
            laufend += zahl(u["betrag"])
        if jahr == "alle" or u["datum"][:4] == jahr:
            liste.append((u, laufend if zaehlt else None))
    liste.reverse()
    return render_template(
        "konto.html", k=k, umsaetze=liste, jahre=jahre, jahr=jahr, saldo=b.konto_saldo(con(), k, _heute()),
        heute=_heute(), kontoarten=KONTOARTEN,
    )


@bp.post("/konten/<int:id_>/umsatz")
def umsatz_neu(id_):
    zeile_oder_404("SELECT id FROM konto WHERE id = ?", id_)
    try:
        werte = (id_, datum(feld("datum")), text_aus(zahl(feld("betrag"))), feld("text"), feld("gegenpartei"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        con().execute("INSERT INTO umsatz (konto_id, datum, betrag, text, gegenpartei) VALUES (?, ?, ?, ?, ?)", werte)
        con().commit()
        flash("Umsatz eingetragen.", "ok")
    return weiter(f"konten/{id_}")


@bp.post("/konten/<int:id_>/saldo")
def saldo_abgleichen(id_):
    """Trägt die Differenz zum tatsächlichen Kontostand als Korrekturbuchung ein."""
    k = zeile_oder_404("SELECT * FROM konto WHERE id = ?", id_)
    try:
        tag = datum(feld("datum"))
        ist = zahl(feld("saldo"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
        return weiter(f"konten/{id_}")
    if tag <= k["anfangsdatum"]:
        flash("Das Datum muss nach dem Anfangsdatum des Kontos liegen. Sonst den Anfangssaldo ändern.", "fehler")
        return weiter(f"konten/{id_}")
    differenz = ist - b.konto_saldo(con(), k, tag)
    if differenz == 0:
        flash("Der Saldo stimmt bereits.", "ok")
    else:
        con().execute(
            "INSERT INTO umsatz (konto_id, datum, betrag, text, quelle) VALUES (?, ?, ?, 'Saldenabgleich', 'abgleich')",
            (id_, tag, text_aus(differenz)),
        )
        con().commit()
        flash(f"Korrekturbuchung über {euro(differenz)} eingetragen.", "ok")
    return weiter(f"konten/{id_}")


@bp.post("/umsatz/<int:id_>/loeschen")
def umsatz_loeschen(id_):
    u = zeile_oder_404("SELECT konto_id FROM umsatz WHERE id = ?", id_)
    con().execute("DELETE FROM umsatz WHERE id = ?", (id_,))
    con().commit()
    flash("Umsatz gelöscht.", "ok")
    return weiter(f"konten/{u['konto_id']}")


@bp.post("/konten/<int:id_>/loeschen")
def konto_loeschen(id_):
    zeile_oder_404("SELECT id FROM konto WHERE id = ?", id_)
    con().execute("DELETE FROM konto WHERE id = ?", (id_,))
    con().commit()
    flash("Konto mit allen Umsätzen gelöscht.", "ok")
    return weiter("konten")


# ---------------------------------------------------------------- CSV-Import

TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def _importverzeichnis():
    pfad = db.datenverzeichnis() / "import"
    pfad.mkdir(exist_ok=True)
    grenze = time.time() - 86400
    for alt in pfad.iterdir():
        if alt.stat().st_mtime < grenze:
            alt.unlink(missing_ok=True)
    return pfad


def _hochladen(ziel: str, id_: int, zurueck: str):
    datei = request.files.get("datei")
    if not datei or not datei.filename:
        flash("Bitte eine CSV-Datei auswählen.", "fehler")
        return weiter(zurueck)
    roh = datei.read(csvimport.MAX_GROESSE + 1)
    try:
        csvimport.lesen(roh)
    except Eingabefehler as e:
        flash(str(e), "fehler")
        return weiter(zurueck)
    token = secrets.token_urlsafe(18)
    verzeichnis = _importverzeichnis()
    (verzeichnis / f"{token}.csv").write_bytes(roh)
    (verzeichnis / f"{token}.json").write_text(json.dumps({"ziel": ziel, "id": id_, "name": datei.filename[:200]}))
    return weiter(f"import/{token}")


@bp.post("/konten/<int:id_>/import")
def konto_import(id_):
    zeile_oder_404("SELECT id FROM konto WHERE id = ?", id_)
    return _hochladen("konto", id_, f"konten/{id_}")


@bp.post("/depots/<int:id_>/import")
def depot_import(id_):
    zeile_oder_404("SELECT id FROM depot WHERE id = ?", id_)
    return _hochladen("depot", id_, f"depots/{id_}")


@bp.route("/import/<token>", methods=["GET", "POST"])
def import_zuordnen(token):
    if not TOKEN.match(token):
        abort(404)
    verzeichnis = _importverzeichnis()
    try:
        meta = json.loads((verzeichnis / f"{token}.json").read_text())
        roh = (verzeichnis / f"{token}.csv").read_bytes()
    except OSError:
        flash("Der Import ist abgelaufen. Bitte die Datei erneut hochladen.", "fehler")
        return weiter()
    tabelle = "konto" if meta["ziel"] == "konto" else "depot"
    ziel = zeile_oder_404(f"SELECT * FROM {tabelle} WHERE id = ?", meta["id"])
    zurueck = f"{'konten' if tabelle == 'konto' else 'depots'}/{ziel['id']}"
    felder = csvimport.FELDER_KONTO if tabelle == "konto" else csvimport.FELDER_DEPOT

    vorlage = json.loads(ziel["csv_vorlage"]) if ziel["csv_vorlage"] else {}
    kopf = request.values.get("kopfzeile", type=int)
    if kopf is not None:
        kopf -= 1
    elif "kopfzeile" in vorlage:
        kopf = vorlage["kopfzeile"]
    datei = csvimport.lesen(roh, kopf)

    if request.method == "POST" and request.form.get("schritt") in ("pruefen", "importieren"):
        zuordnung = {f: int(request.form[f]) for f in felder
                     if request.form.get(f, "").isdigit() and int(request.form[f]) < len(datei.spalten)}
    else:
        nach_name = {s: i for i, s in enumerate(datei.spalten)}
        zuordnung = {f: nach_name[s] for f, s in vorlage.get("spalten", {}).items() if s in nach_name}
        if not zuordnung:
            zuordnung = csvimport.vorschlag(datei.spalten, felder)

    ergebnis = None
    if request.method == "POST" and request.form.get("schritt") in ("pruefen", "importieren"):
        ergebnis = (csvimport.umsaetze if tabelle == "konto" else csvimport.transaktionen)(datei, zuordnung)
        vorhanden = {r[0] for r in con().execute(
            f"SELECT hash FROM {'umsatz' if tabelle == 'konto' else 'transaktion'} "
            f"WHERE {tabelle}_id = ? AND hash IS NOT NULL", (ziel["id"],))}
        for s in ergebnis.saetze:
            s["doppelt"] = s["hash"] in vorhanden
        if request.form.get("schritt") == "importieren" and ergebnis.saetze:
            neu = _import_schreiben(tabelle, ziel, ergebnis.saetze)
            con().execute(
                f"UPDATE {tabelle} SET csv_vorlage = ? WHERE id = ?",
                (json.dumps({"kopfzeile": datei.kopfzeile,
                             "spalten": {f: datei.spalten[i] for f, i in zuordnung.items()}}), ziel["id"]),
            )
            con().commit()
            (verzeichnis / f"{token}.csv").unlink(missing_ok=True)
            (verzeichnis / f"{token}.json").unlink(missing_ok=True)
            flash(f"{neu} Einträge übernommen, {len(ergebnis.saetze) - neu} schon vorhanden, "
                  f"{len(ergebnis.fehler)} Zeilen übersprungen.", "ok")
            if tabelle == "konto":
                vor_anfang = sum(1 for s in ergebnis.saetze if s["datum"] <= ziel["anfangsdatum"])
                if vor_anfang:
                    flash(f"{vor_anfang} Umsätze liegen am oder vor dem Anfangsdatum des Kontos und zählen nicht "
                          "zum Saldo.", "hinweis")
            return weiter(zurueck)

    return render_template(
        "import.html", datei=datei, felder=felder, zuordnung=zuordnung, ergebnis=ergebnis, ziel=ziel,
        tabelle=tabelle, name=meta["name"], zurueck=zurueck, token=token,
        transaktionsarten=TRANSAKTIONSARTEN,
    )


def _wertpapier_id(isin: str, name: str) -> int:
    zeile = con().execute("SELECT id FROM wertpapier WHERE isin = ?", (isin,)).fetchone()
    if zeile:
        return zeile["id"]
    return con().execute("INSERT INTO wertpapier (name, isin) VALUES (?, ?)", (name or isin, isin)).lastrowid


def _import_schreiben(tabelle, ziel, saetze) -> int:
    neu = 0
    for s in saetze:
        if tabelle == "konto":
            cur = con().execute(
                "INSERT OR IGNORE INTO umsatz (konto_id, datum, betrag, text, gegenpartei, quelle, hash) "
                "VALUES (?, ?, ?, ?, ?, 'csv', ?)",
                (ziel["id"], s["datum"], s["betrag"], s["text"], s["gegenpartei"], s["hash"]),
            )
        else:
            cur = con().execute(
                "INSERT OR IGNORE INTO transaktion (depot_id, wertpapier_id, datum, art, stueck, kurs, betrag, "
                "gebuehren, steuern, quelle, hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'csv', ?)",
                (ziel["id"], _wertpapier_id(s["isin"], s["name"]), s["datum"], s["art"], s["stueck"], s["kurs"],
                 s["betrag"], s["gebuehren"], s["steuern"], s["hash"]),
            )
        neu += cur.rowcount
    return neu


# ---------------------------------------------------------------- Depots

DEPOT_FELDER = [
    {"name": "name", "label": "Name", "typ": "text", "pflicht": True},
    {"name": "institut", "label": "Bank / Broker", "typ": "text"},
    {"name": "notiz", "label": "Notiz", "typ": "textarea"},
    {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
]


@bp.get("/depots")
def depots():
    zeilen = [(d, b.depot_wert(con(), d["id"], _heute()))
              for d in con().execute("SELECT * FROM depot ORDER BY aktiv DESC, name")]
    summe = sum((w for d, w in zeilen if d["aktiv"]), NULL)
    return render_template("depots.html", depots=zeilen, summe=summe)


@bp.route("/depots/neu", methods=["GET", "POST"])
def depot_neu():
    return bearbeiten("depot", DEPOT_FELDER, "Neues Depot", "depots", nach_speichern=lambda i: f"depots/{i}")


@bp.route("/depots/<int:id_>/bearbeiten", methods=["GET", "POST"])
def depot_bearbeiten(id_):
    return bearbeiten("depot", DEPOT_FELDER, "Depot bearbeiten", f"depots/{id_}", id_)


@bp.get("/depots/<int:id_>")
def depot(id_):
    d = zeile_oder_404("SELECT * FROM depot WHERE id = ?", id_)
    positionen = b.depot_positionen(con(), id_, _heute())
    transaktionen = con().execute(
        """SELECT t.*, w.name, w.isin FROM transaktion t JOIN wertpapier w ON w.id = t.wertpapier_id
           WHERE t.depot_id = ? ORDER BY t.datum DESC, t.id DESC""", (id_,)).fetchall()
    offen = [p for p in positionen if p.offen]
    summen = {
        "marktwert": sum((p.marktwert for p in offen), NULL),
        "einstand": sum((p.einstand for p in offen), NULL),
        "realisiert": sum((p.realisiert for p in positionen), NULL),
        "dividenden": sum((p.dividenden for p in positionen), NULL),
    }
    summen["unrealisiert"] = summen["marktwert"] - summen["einstand"]
    wertpapiere = con().execute("SELECT isin, name FROM wertpapier ORDER BY name").fetchall()
    return render_template(
        "depot.html", d=d, positionen=positionen, transaktionen=transaktionen, summen=summen,
        wertpapiere=wertpapiere, arten=TRANSAKTIONSARTEN, heute=_heute(),
    )


@bp.post("/depots/<int:id_>/transaktion")
def transaktion_neu(id_):
    zeile_oder_404("SELECT id FROM depot WHERE id = ?", id_)
    try:
        art = feld("art")
        if art not in TRANSAKTIONSARTEN:
            raise Eingabefehler("Art fehlt")
        isin = feld("isin").upper().replace(" ", "")
        if len(isin) != 12:
            raise Eingabefehler("Die ISIN hat 12 Zeichen.")
        werte = {f: abs(zahl(feld(f), leer_ist_null=True)) for f in ("stueck", "kurs", "betrag", "gebuehren", "steuern")}
        tag = datum(feld("datum"))
        if art != "dividende" and werte["stueck"] == 0:
            raise Eingabefehler("Stückzahl fehlt")
        if art in ("kauf", "verkauf") and werte["kurs"] == 0 and werte["betrag"] == 0:
            raise Eingabefehler("Kurs oder Kurswert angeben")
        if art == "dividende" and werte["betrag"] == 0:
            raise Eingabefehler("Betrag der Ausschüttung fehlt")
        if art != "dividende":
            if werte["kurs"] == 0:
                werte["kurs"] = werte["betrag"] / werte["stueck"]
            if werte["betrag"] == 0:
                werte["betrag"] = werte["kurs"] * werte["stueck"]
    except Eingabefehler as e:
        flash(str(e), "fehler")
        return weiter(f"depots/{id_}")
    wp = _wertpapier_id(isin, feld("name", 200))
    con().execute(
        "INSERT INTO transaktion (depot_id, wertpapier_id, datum, art, stueck, kurs, betrag, gebuehren, steuern, notiz) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (id_, wp, tag, art, *(text_aus(werte[f]) for f in ("stueck", "kurs", "betrag", "gebuehren", "steuern")),
         feld("notiz")),
    )
    con().commit()
    flash("Transaktion eingetragen.", "ok")
    return weiter(f"depots/{id_}")


@bp.post("/transaktion/<int:id_>/loeschen")
def transaktion_loeschen(id_):
    t = zeile_oder_404("SELECT depot_id FROM transaktion WHERE id = ?", id_)
    con().execute("DELETE FROM transaktion WHERE id = ?", (id_,))
    con().commit()
    flash("Transaktion gelöscht.", "ok")
    return weiter(f"depots/{t['depot_id']}")


@bp.post("/depots/<int:id_>/loeschen")
def depot_loeschen(id_):
    zeile_oder_404("SELECT id FROM depot WHERE id = ?", id_)
    con().execute("DELETE FROM depot WHERE id = ?", (id_,))
    con().commit()
    flash("Depot mit allen Transaktionen gelöscht.", "ok")
    return weiter("depots")


# ---------------------------------------------------------------- Wertpapiere und Kurse

WERTPAPIER_FELDER = [
    {"name": "name", "label": "Name", "typ": "text", "pflicht": True},
    {"name": "isin", "label": "ISIN", "typ": "text", "pflicht": True},
    {"name": "wkn", "label": "WKN", "typ": "text"},
    {"name": "art", "label": "Art", "typ": "select", "optionen": WERTPAPIERARTEN},
    {"name": "symbol", "label": "Symbol für den Kursabruf", "typ": "text",
     "hilfe": "Yahoo-Finance-Symbol eines Handelsplatzes in EUR, z. B. EUNL.DE (Xetra). Leer = nur Kurse von Hand."},
]


@bp.get("/wertpapiere")
def wertpapiere():
    zeilen = []
    for w in con().execute("SELECT * FROM wertpapier ORDER BY name"):
        kurs, kursdatum = b.letzter_kurs(con(), w["id"], _heute())
        zeilen.append((w, kurs, kursdatum))
    from . import optionen
    return render_template("wertpapiere.html", wertpapiere=zeilen, arten=WERTPAPIERARTEN,
                           kursabruf=optionen().get("kursabruf", False))


@bp.route("/wertpapiere/<int:id_>", methods=["GET", "POST"])
def wertpapier(id_):
    w = zeile_oder_404("SELECT * FROM wertpapier WHERE id = ?", id_)
    if request.method == "POST":
        try:
            werte = formular_lesen(WERTPAPIER_FELDER)
            werte["isin"] = werte["isin"].upper().replace(" ", "")
            if len(werte["isin"]) != 12:
                raise Eingabefehler("Die ISIN hat 12 Zeichen.")
            speichern("wertpapier", werte, id_)
        except (Eingabefehler, sqlite3.IntegrityError) as e:
            flash(str(e) if isinstance(e, Eingabefehler) else "Diese ISIN gibt es schon.", "fehler")
        else:
            flash("Gespeichert.", "ok")
            return weiter(f"wertpapiere/{id_}")
    kurse_ = con().execute("SELECT * FROM kurs WHERE wertpapier_id = ? ORDER BY datum DESC LIMIT 60",
                           (id_,)).fetchall()
    return render_template("wertpapier.html", w=w, felder=formular(WERTPAPIER_FELDER, w), kurse=kurse_,
                           heute=_heute())


@bp.post("/wertpapiere/<int:id_>/kurs")
def kurs_neu(id_):
    zeile_oder_404("SELECT id FROM wertpapier WHERE id = ?", id_)
    try:
        tag, kurs = datum(feld("datum")), zahl(feld("kurs"))
        if kurs <= 0:
            raise Eingabefehler("Der Kurs muss größer als null sein.")
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        con().execute(
            "INSERT INTO kurs (wertpapier_id, datum, kurs, quelle) VALUES (?, ?, ?, 'manuell') "
            "ON CONFLICT (wertpapier_id, datum) DO UPDATE SET kurs = excluded.kurs, quelle = 'manuell'",
            (id_, tag, text_aus(kurs)),
        )
        con().commit()
        flash("Kurs eingetragen.", "ok")
    return weiter(f"wertpapiere/{id_}")


@bp.post("/wertpapiere/<int:id_>/kurs/<tag>/loeschen")
def kurs_loeschen(id_, tag):
    con().execute("DELETE FROM kurs WHERE wertpapier_id = ? AND datum = ?", (id_, tag))
    con().commit()
    flash("Kurs gelöscht.", "ok")
    return weiter(f"wertpapiere/{id_}")


@bp.post("/kurse/abrufen")
def kurse_abrufen():
    ok, fehler = kurse.alle_abrufen(con())
    flash(f"Kursabruf: {ok} übernommen, {fehler} Fehler.", "ok" if not fehler else "hinweis")
    return weiter("wertpapiere")


@bp.post("/wertpapiere/<int:id_>/loeschen")
def wertpapier_loeschen(id_):
    zeile_oder_404("SELECT id FROM wertpapier WHERE id = ?", id_)
    if con().execute("SELECT 1 FROM transaktion WHERE wertpapier_id = ?", (id_,)).fetchone():
        flash("Das Wertpapier hat noch Transaktionen und kann nicht gelöscht werden.", "fehler")
        return weiter(f"wertpapiere/{id_}")
    con().execute("DELETE FROM wertpapier WHERE id = ?", (id_,))
    con().commit()
    flash("Wertpapier gelöscht.", "ok")
    return weiter("wertpapiere")


# ---------------------------------------------------------------- Sachwerte

SACHWERT_FELDER = [
    {"name": "name", "label": "Bezeichnung", "typ": "text", "pflicht": True},
    {"name": "kategorie", "label": "Kategorie", "typ": "select", "optionen": SACHWERTKATEGORIEN},
    {"name": "notiz", "label": "Notiz", "typ": "textarea"},
    {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
]


@bp.get("/sachwerte")
def sachwerte():
    zeilen = [(s, b.sachwert_wert(con(), s["id"], _heute()))
              for s in con().execute("SELECT * FROM sachwert ORDER BY aktiv DESC, name")]
    summe = sum((w for s, w in zeilen if s["aktiv"]), NULL)
    return render_template("sachwerte.html", sachwerte=zeilen, summe=summe, kategorien=SACHWERTKATEGORIEN)


@bp.route("/sachwerte/neu", methods=["GET", "POST"])
def sachwert_neu():
    return bearbeiten("sachwert", SACHWERT_FELDER, "Neuer Sachwert", "sachwerte",
                      nach_speichern=lambda i: f"sachwerte/{i}")


@bp.route("/sachwerte/<int:id_>/bearbeiten", methods=["GET", "POST"])
def sachwert_bearbeiten(id_):
    return bearbeiten("sachwert", SACHWERT_FELDER, "Sachwert bearbeiten", f"sachwerte/{id_}", id_)


@bp.get("/sachwerte/<int:id_>")
def sachwert(id_):
    s = zeile_oder_404("SELECT * FROM sachwert WHERE id = ?", id_)
    eintraege = con().execute("SELECT * FROM bewertung WHERE sachwert_id = ? ORDER BY datum DESC, id DESC",
                              (id_,)).fetchall()
    return render_template("verlauf.html", art="sachwert", e=s, eintraege=eintraege, heute=_heute(),
                           wert=b.sachwert_wert(con(), id_, _heute()), kategorien=SACHWERTKATEGORIEN)


@bp.post("/sachwerte/<int:id_>/eintrag")
def bewertung_neu(id_):
    zeile_oder_404("SELECT id FROM sachwert WHERE id = ?", id_)
    try:
        werte = (id_, datum(feld("datum")), text_aus(zahl(feld("betrag"))), feld("notiz"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        con().execute("INSERT INTO bewertung (sachwert_id, datum, wert, notiz) VALUES (?, ?, ?, ?)", werte)
        con().commit()
        flash("Bewertung eingetragen.", "ok")
    return weiter(f"sachwerte/{id_}")


@bp.post("/bewertung/<int:id_>/loeschen")
def bewertung_loeschen(id_):
    e = zeile_oder_404("SELECT sachwert_id FROM bewertung WHERE id = ?", id_)
    con().execute("DELETE FROM bewertung WHERE id = ?", (id_,))
    con().commit()
    flash("Bewertung gelöscht.", "ok")
    return weiter(f"sachwerte/{e['sachwert_id']}")


@bp.post("/sachwerte/<int:id_>/loeschen")
def sachwert_loeschen(id_):
    zeile_oder_404("SELECT id FROM sachwert WHERE id = ?", id_)
    con().execute("DELETE FROM sachwert WHERE id = ?", (id_,))
    con().commit()
    flash("Sachwert gelöscht.", "ok")
    return weiter("sachwerte")


# ---------------------------------------------------------------- Schulden

SCHULD_FELDER = [
    {"name": "name", "label": "Bezeichnung", "typ": "text", "pflicht": True},
    {"name": "glaeubiger", "label": "Gläubiger", "typ": "text"},
    {"name": "beginn", "label": "Beginn", "typ": "date", "pflicht": True},
    {"name": "ursprungsbetrag", "label": "Ursprungsbetrag", "typ": "zahl", "pflicht": True},
    {"name": "zinssatz", "label": "Sollzins in % p. a.", "typ": "zahl"},
    {"name": "rate", "label": "Monatliche Rate", "typ": "zahl"},
    {"name": "notiz", "label": "Notiz", "typ": "textarea"},
    {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
]


@bp.get("/schulden")
def schulden():
    zeilen = [(s, b.schuld_stand(con(), s, _heute()))
              for s in con().execute("SELECT * FROM schuld ORDER BY aktiv DESC, name")]
    summe = sum((w for s, w in zeilen if s["aktiv"]), NULL)
    return render_template("schulden.html", schulden=zeilen, summe=summe)


@bp.route("/schulden/neu", methods=["GET", "POST"])
def schuld_neu():
    return bearbeiten("schuld", SCHULD_FELDER, "Neue Schuld", "schulden", nach_speichern=lambda i: f"schulden/{i}")


@bp.route("/schulden/<int:id_>/bearbeiten", methods=["GET", "POST"])
def schuld_bearbeiten(id_):
    return bearbeiten("schuld", SCHULD_FELDER, "Schuld bearbeiten", f"schulden/{id_}", id_)


@bp.get("/schulden/<int:id_>")
def schuld(id_):
    s = zeile_oder_404("SELECT * FROM schuld WHERE id = ?", id_)
    eintraege = con().execute("SELECT *, betrag AS wert FROM restschuld WHERE schuld_id = ? ORDER BY datum DESC, id DESC",
                              (id_,)).fetchall()
    stand = b.schuld_stand(con(), s, _heute())
    getilgt = zahl(s["ursprungsbetrag"]) - stand
    return render_template("verlauf.html", art="schuld", e=s, eintraege=eintraege, heute=_heute(), wert=stand,
                           getilgt=getilgt, zinsen_monat=_zinsen_monat(s, stand))


def _zinsen_monat(s, stand: Decimal) -> Decimal | None:
    if not s["zinssatz"]:
        return None
    return stand * zahl(s["zinssatz"]) / 100 / 12


@bp.post("/schulden/<int:id_>/eintrag")
def restschuld_neu(id_):
    zeile_oder_404("SELECT id FROM schuld WHERE id = ?", id_)
    try:
        werte = (id_, datum(feld("datum")), text_aus(abs(zahl(feld("betrag")))), feld("notiz"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        con().execute("INSERT INTO restschuld (schuld_id, datum, betrag, notiz) VALUES (?, ?, ?, ?)", werte)
        con().commit()
        flash("Restschuld eingetragen.", "ok")
    return weiter(f"schulden/{id_}")


@bp.post("/restschuld/<int:id_>/loeschen")
def restschuld_loeschen(id_):
    e = zeile_oder_404("SELECT schuld_id FROM restschuld WHERE id = ?", id_)
    con().execute("DELETE FROM restschuld WHERE id = ?", (id_,))
    con().commit()
    flash("Eintrag gelöscht.", "ok")
    return weiter(f"schulden/{e['schuld_id']}")


@bp.post("/schulden/<int:id_>/loeschen")
def schuld_loeschen(id_):
    zeile_oder_404("SELECT id FROM schuld WHERE id = ?", id_)
    con().execute("DELETE FROM schuld WHERE id = ?", (id_,))
    con().commit()
    flash("Schuld gelöscht.", "ok")
    return weiter("schulden")
