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
from . import csvimport, darlehen, db, diagramm, dienste, kurse, regelmaessig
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


def benutzer() -> str:
    """HA-Benutzer-ID aus dem Ingress-Kopf; gesetzt in create_app vor jeder Anfrage."""
    return g.benutzer


def eigen(tabelle: str, id_: int):
    """Datensatz des angemeldeten Benutzers oder 404 (auch wenn er einem anderen gehört)."""
    if tabelle not in dienste.TABELLEN_MIT_BENUTZER:
        raise ValueError(tabelle)
    return zeile_oder_404(f"SELECT * FROM {tabelle} WHERE id = ? AND benutzer = ?", id_, benutzer())


def wertpapier_oder_404(id_: int):
    w = dienste.wertpapier_sichtbar(con(), id_, benutzer())
    if w is None:
        abort(404)
    return w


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
            if f["typ"] == "select":
                f["wert"] = "" if f["wert"] is None else str(f["wert"])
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


def bearbeiten(tabelle, felder, titel, zurueck, id_=None, nach_speichern=None, pruefen=None, loeschen_pfad=None):
    zeile = eigen(tabelle, id_) if id_ else None
    if request.method == "POST":
        try:
            werte = formular_lesen(felder)
            if pruefen:
                werte = pruefen(werte)
        except Eingabefehler as e:
            flash(str(e), "fehler")
        else:
            if id_ is None:
                werte["benutzer"] = benutzer()
            neu = speichern(tabelle, werte, id_)
            flash("Gespeichert.", "ok")
            return weiter(nach_speichern(neu) if nach_speichern else zurueck)
    return render_template("formular.html", titel=titel, felder=formular(felder, zeile), zurueck=zurueck,
                           loeschen_pfad=loeschen_pfad)


def _heute():
    return date.today().isoformat()


def zeitraum() -> tuple[str, int | None]:
    schluessel = request.args.get("zeitraum", "24")
    if schluessel not in b.ZEITRAEUME:
        schluessel = "24"
    return schluessel, b.ZEITRAEUME[schluessel][1]


def kategorie_diagramm(posten, wert_am, start_von, monate, summe_name="Summe", max_linien=7):
    """Ein Diagramm mit je einer Linie pro Posten und der Summe, an gemeinsamen Stichtagen."""
    starts = [start_von(x) for x in posten if start_von(x)]
    if not starts:
        return diagramm.linien([])
    tage = b.stichtage(min(starts), _heute(), monate)
    reihen, summen = [], {d: NULL for d in tage}
    for i, x in enumerate(posten):
        start = start_von(x)
        punkte = []
        for d in tage:
            wert = wert_am(x, d) if start and d >= start else None
            punkte.append((d, wert))
            if wert is not None:
                summen[d] += wert
        if i < max_linien:
            reihen.append(diagramm.Reihe(x["name"], punkte, klasse=f"r{i + 2}"))
    if len(posten) > 1:
        reihen.insert(0, diagramm.Reihe(summe_name, list(summen.items()), klasse="r1", flaeche=True))
    elif reihen:
        reihen[0].flaeche, reihen[0].klasse = True, "r1"
    return diagramm.linien(reihen)


# ---------------------------------------------------------------- Übersicht

@bp.get("/")
def uebersicht():
    v = b.vermoegen(con(), benutzer=benutzer())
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
    for wp in con().execute("SELECT name, letzter_abruf_fehler FROM wertpapier WHERE letzter_abruf_fehler <> '' AND "
                            + dienste.SICHTBARE_WERTPAPIERE, {"benutzer": benutzer()}):
        hinweise.append(f"Kursabruf {wp['name']}: {wp['letzter_abruf_fehler']}")
    schluessel, monate = zeitraum()
    verlauf = b.verlauf_gesamt(con(), monate, benutzer=benutzer())
    reihen = [
        diagramm.Reihe("Nettovermögen", [(x.stichtag, x.netto) for x in verlauf], "r1", flaeche=True),
        diagramm.Reihe("Konten", [(x.stichtag, x.summe_konten) for x in verlauf], "r2"),
        diagramm.Reihe("Depots", [(x.stichtag, x.summe_depots) for x in verlauf], "r3"),
        diagramm.Reihe("Sachwerte", [(x.stichtag, x.summe_sachwerte) for x in verlauf], "r4"),
        diagramm.Reihe("Schulden", [(x.stichtag, x.summe_schulden) for x in verlauf], "r5", gestrichelt=True),
    ]
    reihen = [r for r in reihen if r.klasse == "r1" or any(w for _, w in r.punkte)]
    entwicklung = None
    if len(verlauf) >= 2:
        entwicklung = verlauf[-1].netto - verlauf[0].netto, verlauf[0].stichtag
    aktiva, passiva = bilanz(v)
    summe_a = sum((w for _, zeilen in aktiva for _, _, w in zeilen), NULL)
    summe_p = sum((w for _, zeilen in passiva for _, _, w in zeilen), NULL)
    farben = ["r1", "r2", "r3", "r4", "r6", "r7", "r8", "r9"]
    teile_a = [diagramm.Teil(gr, sum((w for _, _, w in z), NULL), farben[i % len(farben)]) for i, (gr, z) in enumerate(aktiva)]
    teile_p = [diagramm.Teil(gr, sum((w for _, _, w in z), NULL), "neg" if i % 2 == 0 else "neg2")
               for i, (gr, z) in enumerate(passiva)]
    if summe_a > summe_p:
        teile_p.append(diagramm.Teil("Nettovermögen", summe_a - summe_p, "leer"))
    bild_bilanz = diagramm.balken([("Vermögen", teile_a), ("Verbindlichkeiten", teile_p)],
                                  notiz={1: f"Netto {euro(v.netto)}"} if summe_a > summe_p else None)
    gliederung = []
    for i, (gr, z) in enumerate(aktiva):
        gliederung.append(diagramm.Teil(gr, sum((w for _, _, w in z), NULL), farben[i % len(farben)]))
    bild_gliederung = diagramm.kreis(gliederung, mitte=euro(summe_a).replace(",00 €", " €"))
    return render_template(
        "uebersicht.html", v=v, diagramm=diagramm.linien(reihen), hinweise=sorted(set(hinweise)),
        aktiva=aktiva, passiva=passiva, summe_a=summe_a, summe_p=summe_p, bild_bilanz=bild_bilanz,
        bild_gliederung=bild_gliederung,
        kontoarten=KONTOARTEN, kategorien=SACHWERTKATEGORIEN, zeitraum=schluessel, entwicklung=entwicklung,
        regel=regelmaessig.auswerten(regelmaessig.alle(con(), benutzer())),
        altdaten=altdaten_anzahl() if g.get("ist_admin") else 0,
    )


def bilanz(v) -> tuple[list, list]:
    """Vermögen und Verbindlichkeiten gruppiert: [(Gruppe, [(Name, Link, Betrag)])].

    Konten im Minus (Dispo, Kreditkarte) stehen als Verbindlichkeit, mit positivem Betrag.
    """
    aktiva: dict[str, list] = {}
    passiva: dict[str, list] = {}
    for k, w in v.konten:
        if w < 0:
            passiva.setdefault("Konten im Minus", []).append((k["name"], f"konten/{k['id']}", -w))
        else:
            gruppe = "Bargeld" if k["art"] == "bar" else "Bankguthaben"
            aktiva.setdefault(gruppe, []).append((k["name"], f"konten/{k['id']}", w))
    for d, w in v.depots:
        aktiva.setdefault("Wertpapiere", []).append((d["name"], f"depots/{d['id']}", w))
    for x, w in v.sachwerte:
        gruppe = SACHWERTKATEGORIEN.get(x["kategorie"], x["kategorie"])
        gruppe = {"Immobilie": "Immobilien", "Fahrzeug": "Fahrzeuge", "Beteiligung": "Beteiligungen",
                  "Forderung": "Forderungen", "Sonstiges": "Sonstige Sachwerte"}.get(gruppe, gruppe)
        aktiva.setdefault(gruppe, []).append((x["name"], f"sachwerte/{x['id']}", w))
    for x, w in v.schulden:
        gruppe = SCHULDKATEGORIEN.get(x["kategorie"], "Sonstiges")
        gruppe = {"Sonstiges": "Sonstige Verbindlichkeiten"}.get(gruppe, gruppe)
        passiva.setdefault(gruppe, []).append((x["name"], f"schulden/{x['id']}", w))
    reihenfolge = ["Bankguthaben", "Bargeld", "Wertpapiere"]
    a = sorted(aktiva.items(), key=lambda g_: (reihenfolge.index(g_[0]) if g_[0] in reihenfolge else 9, g_[0]))
    return a, list(passiva.items())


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
    for k in con().execute("SELECT * FROM konto WHERE benutzer = ? ORDER BY aktiv DESC, name", (benutzer(),)):
        zeilen.append((k, b.konto_saldo(con(), k, _heute())))
    summe = sum((s for k, s in zeilen if s is not None and k["aktiv"]), NULL)
    schluessel, monate = zeitraum()
    aktive = [k for k, _ in zeilen if k["aktiv"]]
    bild = kategorie_diagramm(aktive, lambda k, d: b.konto_saldo(con(), k, d), lambda k: k["anfangsdatum"], monate)
    return render_template("konten.html", konten=zeilen, summe=summe, kontoarten=KONTOARTEN, diagramm=bild,
                           zeitraum=schluessel)


@bp.route("/konten/neu", methods=["GET", "POST"])
def konto_neu():
    return bearbeiten("konto", KONTO_FELDER, "Neues Konto", "konten", nach_speichern=lambda i: f"konten/{i}")


@bp.route("/konten/<int:id_>/bearbeiten", methods=["GET", "POST"])
def konto_bearbeiten(id_):
    return bearbeiten("konto", KONTO_FELDER, "Konto bearbeiten", f"konten/{id_}", id_)


@bp.get("/konten/<int:id_>")
def konto(id_):
    k = eigen("konto", id_)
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
    schluessel, monate = zeitraum()
    bild = diagramm.linie(b.konto_verlauf(con(), k, monate), "Saldo")
    return render_template(
        "konto.html", k=k, umsaetze=liste, jahre=jahre, jahr=jahr, saldo=b.konto_saldo(con(), k, _heute()),
        heute=_heute(), kontoarten=KONTOARTEN, diagramm=bild, zeitraum=schluessel,
    )


@bp.post("/konten/<int:id_>/umsatz")
def umsatz_neu(id_):
    eigen("konto", id_)
    try:
        dienste.umsatz(con(), id_, feld("datum"), feld("betrag"), feld("text"), feld("gegenpartei"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        flash("Umsatz eingetragen.", "ok")
    return weiter(f"konten/{id_}")

@bp.post("/konten/<int:id_>/saldo")
def saldo_abgleichen(id_):
    """Trägt die Differenz zum tatsächlichen Kontostand als Korrekturbuchung ein."""
    k = eigen("konto", id_)
    try:
        differenz = dienste.saldo_abgleichen(con(), k, feld("datum"), feld("saldo"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        flash("Der Saldo stimmt bereits." if differenz == 0
              else f"Korrekturbuchung über {euro(differenz)} eingetragen.", "ok")
    return weiter(f"konten/{id_}")

@bp.post("/umsatz/<int:id_>/loeschen")
def umsatz_loeschen(id_):
    u = zeile_oder_404("SELECT u.konto_id FROM umsatz u JOIN konto k ON k.id = u.konto_id "
                       "WHERE u.id = ? AND k.benutzer = ?", id_, benutzer())
    con().execute("DELETE FROM umsatz WHERE id = ?", (id_,))
    con().commit()
    flash("Umsatz gelöscht.", "ok")
    return weiter(f"konten/{u['konto_id']}")


@bp.post("/konten/<int:id_>/loeschen")
def konto_loeschen(id_):
    eigen("konto", id_)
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
    (verzeichnis / f"{token}.json").write_text(
        json.dumps({"ziel": ziel, "id": id_, "name": datei.filename[:200], "benutzer": benutzer()}))
    return weiter(f"import/{token}")


@bp.post("/konten/<int:id_>/import")
def konto_import(id_):
    eigen("konto", id_)
    return _hochladen("konto", id_, f"konten/{id_}")


@bp.post("/depots/<int:id_>/import")
def depot_import(id_):
    eigen("depot", id_)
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
    if meta.get("benutzer") != benutzer():
        abort(404)
    tabelle = "konto" if meta["ziel"] == "konto" else "depot"
    ziel = eigen(tabelle, meta["id"])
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
    wp, neu = dienste.wertpapier_id(con(), isin, name, benutzer=benutzer())
    if neu:
        g.setdefault("neue_wertpapiere", []).append(wp)
    return wp


@bp.after_app_request
def neue_wertpapiere_abrufen(antwort):
    """Neu angelegte Wertpapiere bekommen sofort Symbol und Kurshistorie, wenn der Kursabruf an ist."""
    if g.get("neue_wertpapiere") and current_app.config.get("KURSABRUF"):
        for wp in g.neue_wertpapiere:
            kurse.im_hintergrund(current_app.config["DB_PFAD"], wp)
    return antwort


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

def depot_felder() -> list[dict]:
    return [
        {"name": "name", "label": "Name", "typ": "text", "pflicht": True},
        {"name": "institut", "label": "Bank / Broker", "typ": "text"},
        {"name": "depotnummer", "label": "Depotnummer", "typ": "text"},
        {"name": "konto_id", "label": "Verrechnungskonto", "typ": "select", "optionen": _konten_auswahl(),
         "hilfe": "Das Konto, über das Käufe, Verkäufe und Ausschüttungen laufen. Es wird beim Depot als Cash "
                  "gezeigt, im Vermögen aber nur einmal (als Konto) gezählt."},
        {"name": "notiz", "label": "Notiz", "typ": "textarea"},
        {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
    ]


def _konten_auswahl() -> dict:
    konten = {"": "– keines –"}
    konten.update({str(k["id"]): k["name"] for k in con().execute(
        "SELECT id, name FROM konto WHERE benutzer = ? ORDER BY aktiv DESC, name", (benutzer(),))})
    return konten


def _konto_pruefen(werte: dict) -> dict:
    kid = werte.get("konto_id")
    werte["konto_id"] = eigen("konto", int(kid))["id"] if kid else None
    return werte


def depot_cash(d) -> tuple[str, Decimal] | None:
    if not d["konto_id"]:
        return None
    k = con().execute("SELECT * FROM konto WHERE id = ? AND benutzer = ?", (d["konto_id"], benutzer())).fetchone()
    if not k:
        return None
    return k, b.konto_saldo(con(), k, _heute()) or NULL


@bp.get("/depots")
def depots():
    zeilen = [(d, b.depot_wert(con(), d["id"], _heute()))
              for d in con().execute("SELECT * FROM depot WHERE benutzer = ? ORDER BY aktiv DESC, name", (benutzer(),))]
    summe = sum((w for d, w in zeilen if d["aktiv"]), NULL)
    schluessel, monate = zeitraum()
    aktive = [d for d, _ in zeilen if d["aktiv"]]
    starts = {r[0]: r[1] for r in con().execute("SELECT depot_id, MIN(datum) FROM transaktion GROUP BY depot_id")}
    bild = kategorie_diagramm(aktive, lambda d, t: b.depot_wert(con(), d["id"], t), lambda d: starts.get(d["id"]), monate)
    cash = {d["id"]: depot_cash(d) for d, _ in zeilen}
    return render_template("depots.html", depots=zeilen, summe=summe, diagramm=bild, zeitraum=schluessel, cash=cash)


@bp.route("/depots/neu", methods=["GET", "POST"])
def depot_neu():
    return bearbeiten("depot", depot_felder(), "Neues Depot", "depots", nach_speichern=lambda i: f"depots/{i}",
                      pruefen=_konto_pruefen)


@bp.route("/depots/<int:id_>/bearbeiten", methods=["GET", "POST"])
def depot_bearbeiten(id_):
    return bearbeiten("depot", depot_felder(), "Depot bearbeiten", f"depots/{id_}", id_, pruefen=_konto_pruefen)


@bp.get("/depots/<int:id_>")
def depot(id_):
    d = eigen("depot", id_)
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
    summen["gv"] = summen["unrealisiert"] + summen["realisiert"] + summen["dividenden"]
    cash = depot_cash(d)
    balken = diagramm.gruppenbalken([
        (p.name if len(p.name) <= 18 else p.name[:17] + "…",
         [diagramm.Teil("Investiert", p.einstand, "r8"), diagramm.Teil("Stand", p.marktwert, "r2")])
        for p in offen]) if offen else None
    wertpapiere = con().execute("SELECT isin, name FROM wertpapier WHERE " + dienste.SICHTBARE_WERTPAPIERE
                                + " ORDER BY name", {"benutzer": benutzer()}).fetchall()
    schluessel, monate = zeitraum()
    v = b.depot_verlauf(con(), id_, monate)
    bild = diagramm.linien([
        diagramm.Reihe("Marktwert", [(t, m) for t, m, _ in v], "r1", flaeche=True),
        diagramm.Reihe("Einstand", [(t, e) for t, _, e in v], "r5", gestrichelt=True),
    ])
    return render_template(
        "depot.html", d=d, positionen=positionen, transaktionen=transaktionen, summen=summen,
        wertpapiere=wertpapiere, arten=TRANSAKTIONSARTEN, heute=_heute(), diagramm=bild, zeitraum=schluessel,
        cash=cash, balken=balken,
    )


@bp.post("/depots/<int:id_>/transaktion")
def transaktion_neu(id_):
    eigen("depot", id_)
    try:
        _, wp, neu = dienste.transaktion(
            con(), id_, feld("art"), feld("datum"), feld("isin"), feld("name", 200), feld("stueck"), feld("kurs"),
            feld("betrag"), feld("gebuehren"), feld("steuern"), feld("notiz"), benutzer=benutzer())
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        if neu:
            g.setdefault("neue_wertpapiere", []).append(wp)
        flash("Transaktion eingetragen.", "ok")
    return weiter(f"depots/{id_}")

@bp.post("/transaktion/<int:id_>/loeschen")
def transaktion_loeschen(id_):
    t = zeile_oder_404("SELECT t.depot_id FROM transaktion t JOIN depot d ON d.id = t.depot_id "
                       "WHERE t.id = ? AND d.benutzer = ?", id_, benutzer())
    con().execute("DELETE FROM transaktion WHERE id = ?", (id_,))
    con().commit()
    flash("Transaktion gelöscht.", "ok")
    return weiter(f"depots/{t['depot_id']}")


@bp.post("/depots/<int:id_>/loeschen")
def depot_loeschen(id_):
    eigen("depot", id_)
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
     "hilfe": "Yahoo-Finance-Symbol eines Handelsplatzes in EUR, z. B. EUNL.DE (Xetra). Bleibt es leer, sucht der "
             "Kursabruf das Symbol selbst über die ISIN."},
]


@bp.get("/wertpapiere")
def wertpapiere():
    zeilen = []
    for w in con().execute("SELECT * FROM wertpapier WHERE " + dienste.SICHTBARE_WERTPAPIERE + " ORDER BY name",
                           {"benutzer": benutzer()}):
        kurs, kursdatum = b.letzter_kurs(con(), w["id"], _heute())
        zeilen.append((w, kurs, kursdatum))
    letzter = con().execute("SELECT wert FROM einstellung WHERE schluessel = 'letzter_kursabruf'").fetchone()
    return render_template("wertpapiere.html", wertpapiere=zeilen, arten=WERTPAPIERARTEN,
                           kursabruf=current_app.config.get("KURSABRUF"),
                           intervall=current_app.config.get("KURSABRUF_STUNDEN"),
                           letzter=letzter[0] if letzter else None)


@bp.route("/wertpapiere/<int:id_>", methods=["GET", "POST"])
def wertpapier(id_):
    w = wertpapier_oder_404(id_)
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
    schluessel, monate = zeitraum()
    bild = diagramm.linie(b.kurs_verlauf(con(), id_, monate), "Kurs", null_zeigen=False)
    return render_template("wertpapier.html", w=w, felder=formular(WERTPAPIER_FELDER, w), kurse=kurse_,
                           heute=_heute(), diagramm=bild, zeitraum=schluessel)


@bp.post("/wertpapiere/<int:id_>/kurs")
def kurs_neu(id_):
    wertpapier_oder_404(id_)
    try:
        dienste.kurs(con(), id_, feld("datum"), feld("kurs"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        flash("Kurs eingetragen.", "ok")
    return weiter(f"wertpapiere/{id_}")

@bp.post("/wertpapiere/<int:id_>/kurs/<tag>/loeschen")
def kurs_loeschen(id_, tag):
    wertpapier_oder_404(id_)
    con().execute("DELETE FROM kurs WHERE wertpapier_id = ? AND datum = ?", (id_, tag))
    con().commit()
    flash("Kurs gelöscht.", "ok")
    return weiter(f"wertpapiere/{id_}")


@bp.post("/kurse/abrufen")
def kurse_abrufen():
    kurse.alle_abrufen(con())
    fehler = con().execute("SELECT COUNT(*) FROM wertpapier WHERE letzter_abruf_fehler <> '' AND "
                           + dienste.SICHTBARE_WERTPAPIERE, {"benutzer": benutzer()}).fetchone()[0]
    flash("Kursabruf abgeschlossen." if not fehler else f"Kursabruf abgeschlossen, {fehler} Wertpapiere mit Fehler.",
          "ok" if not fehler else "hinweis")
    return weiter("wertpapiere")


@bp.post("/wertpapiere/<int:id_>/abrufen")
def wertpapier_abrufen(id_):
    wertpapier_oder_404(id_)
    ok, _ = kurse.alle_abrufen(con(), nur_id=id_)
    w = con().execute("SELECT symbol, letzter_abruf_fehler FROM wertpapier WHERE id = ?", (id_,)).fetchone()
    if ok:
        flash(f"Kurse über {w['symbol']} abgerufen.", "ok")
    else:
        flash(f"Kursabruf fehlgeschlagen: {w['letzter_abruf_fehler']}", "fehler")
    return weiter(f"wertpapiere/{id_}")


@bp.post("/wertpapiere/<int:id_>/loeschen")
def wertpapier_loeschen(id_):
    wertpapier_oder_404(id_)
    if con().execute("SELECT 1 FROM transaktion WHERE wertpapier_id = ?", (id_,)).fetchone():
        flash("Das Wertpapier hat noch Transaktionen und kann nicht gelöscht werden.", "fehler")
        return weiter(f"wertpapiere/{id_}")
    con().execute("DELETE FROM wertpapier WHERE id = ?", (id_,))
    con().commit()
    flash("Wertpapier gelöscht.", "ok")
    return weiter("wertpapiere")


# ---------------------------------------------------------------- Sachwerte

NUTZUNGEN = {"": "–", "selbst": "selbst genutzt", "vermietet": "vermietet", "teilweise": "teilweise vermietet",
             "leer": "leer stehend / unbebaut", "sonstiges": "sonstige Nutzung"}

SACHWERT_FELDER = [
    {"name": "name", "label": "Bezeichnung", "typ": "text", "pflicht": True},
    {"name": "kategorie", "label": "Kategorie", "typ": "select", "optionen": SACHWERTKATEGORIEN},
    {"name": "anschaffung_datum", "label": "Gekauft am", "typ": "date"},
    {"name": "anschaffung_preis", "label": "Kaufpreis (mit Nebenkosten)", "typ": "zahl",
     "hilfe": "Grundlage für Wertentwicklung und Rendite."},
    {"name": "nutzung", "label": "Nutzung", "typ": "select", "optionen": NUTZUNGEN},
    {"name": "adresse", "label": "Adresse / Lage", "typ": "textarea"},
    {"name": "grundbuch", "label": "Grundbuch (Amtsgericht, Blatt, Flurstück)", "typ": "textarea"},
    {"name": "abteilung2", "label": "Abteilung II (Lasten, Beschränkungen)", "typ": "textarea",
     "hilfe": "z. B. Wegerecht, Nießbrauch, Wohnrecht"},
    {"name": "abteilung3", "label": "Abteilung III (Grundschulden, Hypotheken)", "typ": "textarea",
     "hilfe": "z. B. Grundschuld 340.000 € für Allianz Leben"},
    {"name": "notiz", "label": "Notiz", "typ": "textarea"},
    {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
]


@bp.get("/sachwerte")
def sachwerte():
    zeilen = [(s, b.sachwert_wert(con(), s["id"], _heute()))
              for s in con().execute("SELECT * FROM sachwert WHERE benutzer = ? ORDER BY aktiv DESC, name", (benutzer(),))]
    summe = sum((w for s, w in zeilen if s["aktiv"]), NULL)
    schluessel, monate = zeitraum()
    starts = {r[0]: r[1] for r in con().execute("SELECT sachwert_id, MIN(datum) FROM bewertung GROUP BY sachwert_id")}
    aktive = [x for x, _ in zeilen if x["aktiv"]]
    bild = kategorie_diagramm(aktive, lambda x, d: b.sachwert_wert(con(), x["id"], d), lambda x: starts.get(x["id"]),
                              monate)
    return render_template("sachwerte.html", sachwerte=zeilen, summe=summe, kategorien=SACHWERTKATEGORIEN,
                           diagramm=bild, zeitraum=schluessel)


@bp.route("/sachwerte/neu", methods=["GET", "POST"])
def sachwert_neu():
    return bearbeiten("sachwert", SACHWERT_FELDER, "Neuer Sachwert", "sachwerte",
                      nach_speichern=lambda i: f"sachwerte/{i}")


@bp.route("/sachwerte/<int:id_>/bearbeiten", methods=["GET", "POST"])
def sachwert_bearbeiten(id_):
    return bearbeiten("sachwert", SACHWERT_FELDER, "Sachwert bearbeiten", f"sachwerte/{id_}", id_)


@bp.get("/sachwerte/<int:id_>")
def sachwert(id_):
    s = eigen("sachwert", id_)
    heute = _heute()
    eintraege = con().execute("SELECT * FROM bewertung WHERE sachwert_id = ? ORDER BY datum DESC, id DESC",
                              (id_,)).fetchall()
    schluessel, monate = zeitraum()
    bild = diagramm.linie(b.sachwert_verlauf(con(), id_, monate), "Wert")
    wert = b.sachwert_wert(con(), id_, heute)
    darlehen_ = [(x, b.schuld_stand(con(), x, heute)) for x in con().execute(
        "SELECT * FROM schuld WHERE sachwert_id = ? AND benutzer = ? ORDER BY name", (id_, benutzer()))]
    schulden_summe = sum((w for x, w in darlehen_ if x["aktiv"]), NULL)
    alle_posten = list(regelmaessig.eintraege(con(), benutzer(), nur_aktive=True)) + \
        regelmaessig.automatische(con(), benutzer(), heute)
    posten = [(e, regelmaessig.im_schnitt(e, heute) * 12) for e in alle_posten if e["sachwert_id"] == id_]
    ein = sum((w for e, w in posten if w > 0), NULL)
    kosten = -sum((w for e, w in posten if w < 0 and e["kategorie"] != "kredit"), NULL)
    raten = -sum((w for e, w in posten if w < 0 and e["kategorie"] == "kredit"), NULL)
    preis = zahl(s["anschaffung_preis"], leer_ist_null=True)
    kennz = {
        "eigenkapital": wert - schulden_summe,
        "wertaenderung": wert - preis if preis else None,
        "wertaenderung_prozent": (wert - preis) / preis * 100 if preis else None,
        "beleihung": schulden_summe / wert * 100 if wert > 0 and schulden_summe else None,
        "ein": ein, "kosten": kosten, "raten": raten, "netto": ein - kosten, "cashflow": ein - kosten - raten,
        "rendite_kauf": (ein - kosten) / preis * 100 if preis and ein else None,
        "rendite_wert": (ein - kosten) / wert * 100 if wert > 0 and ein else None,
    }
    return render_template("sachwert.html", e=s, eintraege=eintraege, heute=heute, wert=wert,
                           kategorien=SACHWERTKATEGORIEN, nutzungen=NUTZUNGEN, diagramm=bild, zeitraum=schluessel,
                           darlehen=darlehen_, schulden_summe=schulden_summe, posten=posten, k=kennz,
                           rkategorien=regelmaessig.KATEGORIEN)


@bp.post("/sachwerte/<int:id_>/eintrag")
def bewertung_neu(id_):
    eigen("sachwert", id_)
    try:
        dienste.bewertung(con(), id_, feld("datum"), feld("betrag"), feld("notiz"))
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        flash("Bewertung eingetragen.", "ok")
    return weiter(f"sachwerte/{id_}")

@bp.post("/bewertung/<int:id_>/loeschen")
def bewertung_loeschen(id_):
    e = zeile_oder_404("SELECT e.sachwert_id FROM bewertung e JOIN sachwert s ON s.id = e.sachwert_id "
                       "WHERE e.id = ? AND s.benutzer = ?", id_, benutzer())
    con().execute("DELETE FROM bewertung WHERE id = ?", (id_,))
    con().commit()
    flash("Bewertung gelöscht.", "ok")
    return weiter(f"sachwerte/{e['sachwert_id']}")


@bp.post("/sachwerte/<int:id_>/loeschen")
def sachwert_loeschen(id_):
    eigen("sachwert", id_)
    con().execute("DELETE FROM sachwert WHERE id = ?", (id_,))
    con().commit()
    flash("Sachwert gelöscht.", "ok")
    return weiter("sachwerte")


# ---------------------------------------------------------------- Schulden

SCHULDKATEGORIEN = {"immobilie": "Immobiliendarlehen", "ratenkredit": "Ratenkredit", "privat": "Privatdarlehen",
                     "dispo": "Dispo / Kreditrahmen", "sonstiges": "Sonstiges"}


def schuld_felder() -> list[dict]:
    sachwerte = {"": "– keiner –"}
    sachwerte.update({str(x["id"]): x["name"] for x in con().execute(
        "SELECT id, name FROM sachwert WHERE benutzer = ? ORDER BY name", (benutzer(),))})
    return [
        {"name": "name", "label": "Bezeichnung", "typ": "text", "pflicht": True},
        {"name": "kategorie", "label": "Art", "typ": "select", "optionen": SCHULDKATEGORIEN, "vorgabe": "sonstiges"},
        {"name": "glaeubiger", "label": "Gläubiger", "typ": "text"},
        {"name": "vertragsnr", "label": "Vertragsnummer", "typ": "text"},
        {"name": "beginn", "label": "Beginn (Vertrag oder erste Auszahlung)", "typ": "date", "pflicht": True},
        {"name": "ursprungsbetrag", "label": "Darlehensbetrag", "typ": "zahl", "pflicht": True,
         "hilfe": "Ohne Auszahlungen unter „Ereignisse“ gilt er als am Beginn voll ausgezahlt."},
        {"name": "zinssatz", "label": "Sollzins in % p. a.", "typ": "zahl"},
        {"name": "rate", "label": "Monatliche Rate (Zins und Tilgung)", "typ": "zahl",
         "hilfe": "Leer bei Darlehen ohne feste Rate; dann zählen nur Ereignisse."},
        {"name": "erste_rate", "label": "Erste volle Rate am", "typ": "date",
         "hilfe": "Leer: einen Monat nach Beginn. Vorher werden nur Zinsen fällig (Bereitstellungsphase); "
                  "der Tag im Monat ist der Zahltag."},
        {"name": "zinsmethode", "label": "Zinsmethode", "typ": "select", "optionen": darlehen.ZINSMETHODEN,
         "vorgabe": "30/360"},
        {"name": "zins_fest_bis", "label": "Zinsbindung bis", "typ": "date"},
        {"name": "sachwert_id", "label": "Finanziert / besichert", "typ": "select", "optionen": sachwerte,
         "hilfe": "Zum Beispiel die Immobilie; dort erscheint das Darlehen und das Eigenkapital."},
        {"name": "sicherheit", "label": "Sicherheit", "typ": "text",
         "hilfe": "z. B. Grundschuld Abt. III Nr. 1, Abtretung Lebensversicherung"},
        {"name": "sicherheit_betrag", "label": "Betrag der Sicherheit", "typ": "zahl"},
        {"name": "in_regelmaessig", "label": "Rate unter „Regelmäßig“ als Ausgabe zählen", "typ": "checkbox",
         "vorgabe": True, "hilfe": "Abwählen, wenn die Rate dort schon als eigener Posten steht."},
        {"name": "notiz", "label": "Notiz", "typ": "textarea"},
        {"name": "aktiv", "label": "Aktiv (in der Übersicht zeigen)", "typ": "checkbox", "vorgabe": True},
    ]


def _schuld_pruefen(werte: dict) -> dict:
    sid = werte.get("sachwert_id")
    werte["sachwert_id"] = eigen("sachwert", int(sid))["id"] if sid else None
    werte["zinsmethode"] = werte.get("zinsmethode") or "30/360"
    werte["kategorie"] = werte.get("kategorie") or "sonstiges"
    return werte


@bp.get("/schulden")
def schulden():
    zeilen = [(s, b.schuld_stand(con(), s, _heute()))
              for s in con().execute("SELECT * FROM schuld WHERE benutzer = ? ORDER BY aktiv DESC, name", (benutzer(),))]
    summe = sum((w for s, w in zeilen if s["aktiv"]), NULL)
    schluessel, monate = zeitraum()
    aktive = [x for x, _ in zeilen if x["aktiv"]]
    bild = kategorie_diagramm(aktive, lambda x, d: b.schuld_stand(con(), x, d), lambda x: x["beginn"], monate)
    return render_template("schulden.html", schulden=zeilen, summe=summe, diagramm=bild, zeitraum=schluessel,
                           kategorien=SCHULDKATEGORIEN)


@bp.route("/schulden/neu", methods=["GET", "POST"])
def schuld_neu():
    return bearbeiten("schuld", schuld_felder(), "Neues Darlehen / neue Schuld", "schulden",
                      nach_speichern=lambda i: f"schulden/{i}", pruefen=_schuld_pruefen)


@bp.route("/schulden/<int:id_>/bearbeiten", methods=["GET", "POST"])
def schuld_bearbeiten(id_):
    return bearbeiten("schuld", schuld_felder(), "Darlehen bearbeiten", f"schulden/{id_}", id_,
                      pruefen=_schuld_pruefen)


@bp.get("/schulden/<int:id_>")
def schuld(id_):
    s = eigen("schuld", id_)
    heute = _heute()
    ereignisse = con().execute("SELECT * FROM restschuld WHERE schuld_id = ? ORDER BY datum DESC, id DESC",
                               (id_,)).fetchall()
    zeilen = b.schuld_plan(con(), s)
    k = darlehen.kennzahlen(s, zeilen, heute)
    monatlich = darlehen.monatsweise(zeilen)
    verlauf = [(s["beginn"], NULL)] + [(z.datum, max(z.stand, NULL)) for z in zeilen]
    if verlauf[-1][0] < heute:
        verlauf.append((heute, k.stand))
    bild_stand = diagramm.linien([diagramm.Reihe("Restschuld", verlauf, "r5", flaeche=True)],
                                 markierung=(heute, "heute"))
    zahlungen = [(d, zi + t) for d, _, zi, t in monatlich]
    bild_rate = diagramm.linien([diagramm.Reihe("Zahlung (Zins und Tilgung)", zahlungen, "r1"),
                                 diagramm.Reihe("davon Zinsen", [(d, zi) for d, _, zi, _ in monatlich], "r4",
                                                flaeche=True)], markierung=(heute, "heute"))
    jahr = request.args.get("jahr", "")
    details = [z for z in zeilen if z.datum[:4] == jahr] if jahr else []
    sachwert = eigen("sachwert", s["sachwert_id"]) if s["sachwert_id"] else None
    return render_template("darlehen.html", e=s, k=k, ereignisse=ereignisse, jahre=darlehen.jahresuebersicht(zeilen),
                           details=details, jahr=jahr, heute=heute, bild_stand=bild_stand, bild_rate=bild_rate,
                           arten=darlehen.EREIGNISARTEN, kategorien=SCHULDKATEGORIEN, methoden=darlehen.ZINSMETHODEN,
                           sachwert=sachwert)


@bp.post("/schulden/<int:id_>/eintrag")
def restschuld_neu(id_):
    eigen("schuld", id_)
    try:
        dienste.restschuld(con(), id_, feld("datum"), feld("betrag"), feld("notiz"), feld("art") or "saldo")
    except Eingabefehler as e:
        flash(str(e), "fehler")
    else:
        flash("Ereignis eingetragen.", "ok")
    return weiter(f"schulden/{id_}")


@bp.post("/schulden/<int:id_>/loeschen")
def schuld_loeschen(id_):
    eigen("schuld", id_)
    con().execute("DELETE FROM schuld WHERE id = ?", (id_,))
    con().commit()
    flash("Schuld gelöscht.", "ok")
    return weiter("schulden")


# ---------------------------------------------------------------- Regelmäßige Einnahmen und Ausgaben

def regelmaessig_felder() -> list[dict]:
    konten = {"": "– kein bestimmtes Konto –"}
    konten.update({str(k["id"]): k["name"] for k in con().execute(
        "SELECT id, name FROM konto WHERE benutzer = ? AND aktiv = 1 ORDER BY name", (benutzer(),))})
    sachwerte = {"": "– nichts –"}
    sachwerte.update({str(x["id"]): x["name"] for x in con().execute(
        "SELECT id, name FROM sachwert WHERE benutzer = ? ORDER BY name", (benutzer(),))})
    return [
        {"name": "name", "label": "Bezeichnung", "typ": "text", "pflicht": True},
        {"name": "art", "label": "Art", "typ": "select", "optionen": regelmaessig.ARTEN, "vorgabe": "ausgabe"},
        {"name": "betrag", "label": "Betrag je Fälligkeit", "typ": "zahl", "pflicht": True,
         "hilfe": "Immer positiv; ob Einnahme oder Ausgabe, sagt die Art."},
        {"name": "rhythmus", "label": "Rhythmus", "typ": "select",
         "optionen": {str(k): v for k, v in regelmaessig.RHYTHMEN.items()}, "vorgabe": "1"},
        {"name": "erste", "label": "Erste Fälligkeit", "typ": "date", "pflicht": True,
         "hilfe": "Von diesem Tag an wiederholt sich der Posten im Rhythmus, jeweils am selben Tag des Monats."},
        {"name": "ende", "label": "Letzte Fälligkeit (leer: unbefristet)", "typ": "date"},
        {"name": "kategorie", "label": "Kategorie", "typ": "select", "optionen": regelmaessig.KATEGORIEN,
         "vorgabe": "sonstiges",
         "hilfe": "„Sparen / Sparplan“ zählt zur Sparquote, „Kreditrate“ wird getrennt ausgewiesen."},
        {"name": "konto_id", "label": "Konto", "typ": "select", "optionen": konten},
        {"name": "sachwert_id", "label": "Gehört zu (z. B. Immobilie)", "typ": "select", "optionen": sachwerte,
         "hilfe": "Mieteinnahmen und Kosten einer Immobilie ergeben dort die Rendite."},
        {"name": "variabel", "label": "Variabel (Pauschale, z. B. Lebensmittel)", "typ": "checkbox",
         "hilfe": "Geschätzter Durchschnitt statt fester Betrag; wird getrennt ausgewiesen."},
        {"name": "notiz", "label": "Notiz", "typ": "textarea"},
        {"name": "aktiv", "label": "Aktiv (in Auswertung und Prognose)", "typ": "checkbox", "vorgabe": True},
    ]


def _regelmaessig_pruefen(werte: dict) -> dict:
    konto_id = werte.pop("konto_id", "")
    sachwert_id = werte.pop("sachwert_id", "")
    daten = regelmaessig.pruefen(werte)
    daten["konto_id"] = eigen("konto", int(konto_id))["id"] if konto_id else None
    daten["sachwert_id"] = eigen("sachwert", int(sachwert_id))["id"] if sachwert_id else None
    return daten


@bp.get("/regelmaessig")
def regelmaessig_liste():
    heute = _heute()
    liste = list(regelmaessig.eintraege(con(), benutzer())) + regelmaessig.automatische(con(), benutzer(), heute)
    ende_fenster = regelmaessig.zwoelf_monate(heute)
    zeilen = []
    for e in liste:
        naechste = regelmaessig.faelligkeiten(e, heute, ende_fenster)
        zeilen.append((e, regelmaessig.je_monat(e), naechste[0] if naechste else None))
    auswertung = regelmaessig.auswerten(liste, heute)
    prognose = regelmaessig.prognose(con(), liste, benutzer(), 12, heute)
    bild = diagramm.linien([diagramm.Reihe("Konten (Prognose)", prognose, "r1", flaeche=True)])
    a = auswertung
    rest = a.einnahmen - a.ausgaben
    bild_einaus = diagramm.balken(
        [("Einnahmen", [diagramm.Teil("regelmäßige Einnahmen", a.ein_regelmaessig, "pos"),
                        diagramm.Teil("variable Einnahmen", a.ein_variabel, "pos2")]),
         ("Ausgaben", [diagramm.Teil("regelmäßige Ausgaben", a.aus_regelmaessig, "neg"),
                       diagramm.Teil("variable Ausgaben", a.aus_variabel, "neg2")]
          + ([diagramm.Teil("Überschuss", rest, "leer")] if rest > 0 else []))],
        notiz={1: f"Überschuss {euro(rest)}"} if rest > 0 else None)
    try:
        jahr = int(request.args.get("jahr") or heute[:4])
    except ValueError:
        jahr = int(heute[:4])
    jahr = min(max(jahr, 1990), 2100)
    monatsnamen = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")
    jv = regelmaessig.jahresverlauf(liste, jahr)
    bild_jahr = diagramm.gruppenbalken([(monatsnamen[m - 1], [diagramm.Teil("Einnahmen", ein, "pos"),
                                                              diagramm.Teil("Ausgaben", aus, "neg")])
                                        for m, ein, aus in jv])
    return render_template(
        "regelmaessig.html", zeilen=zeilen, a=auswertung, kategorien=regelmaessig.KATEGORIEN,
        bild_einaus=bild_einaus, bild_jahr=bild_jahr, jahr=jahr, jahresverlauf=jv, monatsnamen=monatsnamen,
        rhythmen=regelmaessig.RHYTHMEN, nach_kategorie=regelmaessig.nach_kategorie(liste, heute),
        naechste=regelmaessig.naechste(liste, 60, heute), diagramm=bild, prognose=prognose, heute=heute,
    )


@bp.route("/regelmaessig/neu", methods=["GET", "POST"])
def regelmaessig_neu():
    return bearbeiten("wiederkehrend", regelmaessig_felder(), "Neuer regelmäßiger Posten", "regelmaessig",
                      pruefen=_regelmaessig_pruefen)


@bp.route("/regelmaessig/<int:id_>/bearbeiten", methods=["GET", "POST"])
def regelmaessig_bearbeiten(id_):
    return bearbeiten("wiederkehrend", regelmaessig_felder(), "Regelmäßigen Posten bearbeiten", "regelmaessig", id_,
                      pruefen=_regelmaessig_pruefen)


@bp.post("/regelmaessig/<int:id_>/loeschen")
def regelmaessig_loeschen(id_):
    eigen("wiederkehrend", id_)
    con().execute("DELETE FROM wiederkehrend WHERE id = ?", (id_,))
    con().commit()
    flash("Posten gelöscht.", "ok")
    return weiter("regelmaessig")


# ---------------------------------------------------------------- Verträge

VERTRAGSKATEGORIEN = {"arbeit": "Arbeitsverträge", "miete": "Mietverträge", "versicherung": "Versicherungsverträge",
                      "energie": "Energie und Wasser", "kommunikation": "Telefon, Internet, Rundfunk",
                      "abo": "Abos und Mitgliedschaften", "dienstleistung": "Dienstleistungs-/Kaufverträge",
                      "sonstiges": "Sonstige Verträge"}


def vertrag_felder() -> list[dict]:
    return [
        {"name": "name", "label": "Bezeichnung", "typ": "text", "pflicht": True,
         "hilfe": "z. B. Haftpflichtversicherung privat, Stromvertrag, Arbeitsvertrag"},
        {"name": "kategorie", "label": "Kategorie", "typ": "select", "optionen": VERTRAGSKATEGORIEN,
         "vorgabe": "versicherung"},
        {"name": "partner", "label": "Vertragspartner", "typ": "text"},
        {"name": "vertragsnr", "label": "Vertrags- / Versicherungsnummer", "typ": "text"},
        {"name": "beginn", "label": "Vertragsbeginn", "typ": "date"},
        {"name": "ende", "label": "Vertragsende (leer: unbefristet)", "typ": "date"},
        {"name": "kuendigungsfrist", "label": "Kündigungsfrist", "typ": "text",
         "hilfe": "z. B. 3 Monate zum Ablauf, 1 Monat zum Monatsende"},
        {"name": "gekuendigt_zum", "label": "Gekündigt zum", "typ": "date"},
        {"name": "beitrag", "label": "Beitrag je Fälligkeit", "typ": "zahl",
         "hilfe": "Erscheint automatisch als Ausgabe unter „Regelmäßig“, bis zum Ende oder zur Kündigung."},
        {"name": "rhythmus", "label": "Zahlweise", "typ": "select",
         "optionen": {str(k): v for k, v in regelmaessig.RHYTHMEN.items()}, "vorgabe": "12"},
        {"name": "faellig", "label": "Fällig am (eine Fälligkeit)", "typ": "date",
         "hilfe": "Von hier an im Rhythmus; leer: ab Vertragsbeginn."},
        {"name": "versicherungssumme", "label": "Versicherungssumme", "typ": "zahl"},
        {"name": "selbstbeteiligung", "label": "Selbstbeteiligung", "typ": "zahl"},
        {"name": "konto_id", "label": "Abbuchung von Konto", "typ": "select", "optionen": _konten_auswahl()},
        {"name": "erloschen", "label": "Erloschen (beendet, nur noch im Archiv)", "typ": "checkbox"},
        {"name": "notiz", "label": "Notiz", "typ": "textarea"},
    ]


def _vertrag_pruefen(werte: dict) -> dict:
    werte = _konto_pruefen(werte)
    werte["rhythmus"] = int(werte.get("rhythmus") or 12)
    if werte.get("ende") and werte.get("beginn") and werte["ende"] < werte["beginn"]:
        raise Eingabefehler("Das Vertragsende liegt vor dem Beginn.")
    return werte


def vertrag_status(v, heute: str) -> str:
    if v["erloschen"]:
        return "erloschen"
    ende = min(x for x in (v["ende"], v["gekuendigt_zum"]) if x) if (v["ende"] or v["gekuendigt_zum"]) else ""
    if ende and ende < heute:
        return "abgelaufen"
    if v["gekuendigt_zum"]:
        return "gekündigt"
    return "aktiv"


@bp.get("/vertraege")
def vertraege():
    heute = _heute()
    alle = request.args.get("alle") == "1"
    gruppen: list[tuple[str, list[dict]]] = []
    # aus den übrigen Daten, nur zur Übersicht (gepflegt wird dort)
    konten = [{"name": k["name"], "partner": k["institut"], "nr": k["iban"], "link": f"konten/{k['id']}"}
              for k in con().execute("SELECT * FROM konto WHERE benutzer = ?" + ("" if alle else " AND aktiv = 1")
                                     + " ORDER BY name", (benutzer(),))]
    depots_ = [{"name": d["name"], "partner": d["institut"], "nr": d["depotnummer"], "link": f"depots/{d['id']}"}
               for d in con().execute("SELECT * FROM depot WHERE benutzer = ?" + ("" if alle else " AND aktiv = 1")
                                      + " ORDER BY name", (benutzer(),))]
    beteiligungen = [{"name": s["name"], "partner": "", "nr": "", "link": f"sachwerte/{s['id']}",
                      "beginn": s["anschaffung_datum"]}
                     for s in con().execute("SELECT * FROM sachwert WHERE benutzer = ? AND kategorie = 'beteiligung'"
                                            + ("" if alle else " AND aktiv = 1") + " ORDER BY name", (benutzer(),))]
    schulden_ = [{"name": s["name"], "partner": s["glaeubiger"], "nr": s["vertragsnr"], "link": f"schulden/{s['id']}",
                  "beginn": s["beginn"]}
                 for s in con().execute("SELECT * FROM schuld WHERE benutzer = ?" + ("" if alle else " AND aktiv = 1")
                                        + " ORDER BY name", (benutzer(),))]
    for titel, liste in (("Forderungen (Konten)", konten), ("Depots", depots_), ("Beteiligungen", beteiligungen),
                         ("Verbindlichkeiten", schulden_)):
        if liste:
            gruppen.append((titel, [dict(x, automatisch=True) for x in liste]))
    eigene = con().execute("SELECT v.*, k.name AS konto_name FROM vertrag v LEFT JOIN konto k ON k.id = v.konto_id "
                           "WHERE v.benutzer = ? ORDER BY v.name", (benutzer(),)).fetchall()
    for schluessel, titel in VERTRAGSKATEGORIEN.items():
        zeilen = []
        for v in eigene:
            if v["kategorie"] != schluessel:
                continue
            status = vertrag_status(v, heute)
            if not alle and status in ("erloschen", "abgelaufen"):
                continue
            beitrag = zahl(v["beitrag"], leer_ist_null=True)
            jahr = beitrag * 12 / max(int(v["rhythmus"] or 12), 1) if beitrag else NULL
            zeilen.append({"name": v["name"], "partner": v["partner"], "nr": v["vertragsnr"], "beginn": v["beginn"],
                           "ende": v["ende"], "gekuendigt_zum": v["gekuendigt_zum"], "status": status,
                           "jahresbeitrag": jahr, "link": f"vertraege/{v['id']}", "id": v["id"],
                           "versicherungssumme": v["versicherungssumme"], "selbstbeteiligung": v["selbstbeteiligung"]})
        if zeilen:
            gruppen.append((titel, zeilen))
    beitraege = sum((z["jahresbeitrag"] for _, zs in gruppen for z in zs
                     if not z.get("automatisch") and z["status"] in ("aktiv", "gekündigt")), NULL)
    versicherungen = sum((z["jahresbeitrag"] for t, zs in gruppen if t == VERTRAGSKATEGORIEN["versicherung"]
                          for z in zs if z["status"] in ("aktiv", "gekündigt")), NULL)
    return render_template("vertraege.html", gruppen=gruppen, alle=alle, beitraege=beitraege,
                           versicherungen=versicherungen)


@bp.route("/vertraege/neu", methods=["GET", "POST"])
def vertrag_neu():
    return bearbeiten("vertrag", vertrag_felder(), "Neuer Vertrag", "vertraege", pruefen=_vertrag_pruefen)


@bp.route("/vertraege/<int:id_>", methods=["GET", "POST"])
def vertrag_bearbeiten(id_):
    return bearbeiten("vertrag", vertrag_felder(), "Vertrag bearbeiten", "vertraege", id_, pruefen=_vertrag_pruefen,
                      loeschen_pfad=f"vertraege/{id_}/loeschen")


@bp.post("/vertraege/<int:id_>/loeschen")
def vertrag_loeschen(id_):
    eigen("vertrag", id_)
    con().execute("DELETE FROM vertrag WHERE id = ?", (id_,))
    con().commit()
    flash("Vertrag gelöscht.", "ok")
    return weiter("vertraege")


# ---------------------------------------------------------------- Freistellungsaufträge

# Sparer-Pauschbetrag seit 1.1.2023 (§ 20 Abs. 9 EStG, Jahressteuergesetz 2022); bis 2022 801 / 1.602 €
PAUSCHBETRAG = {"einzeln": Decimal(1000), "gemeinsam": Decimal(2000)}

FREISTELLUNG_FELDER = [
    {"name": "inhaber", "label": "Name (Auftraggeber)", "typ": "text", "pflicht": True},
    {"name": "institut", "label": "Bank", "typ": "text", "pflicht": True},
    {"name": "betrag", "label": "Betrag", "typ": "zahl", "pflicht": True},
    {"name": "gueltig_ab", "label": "Gültig ab", "typ": "date", "pflicht": True},
    {"name": "gueltig_bis", "label": "Gültig bis (leer: unbefristet)", "typ": "date"},
    {"name": "gemeinsam", "label": "Gemeinsamer Auftrag von Ehe- oder Lebenspartnern", "typ": "checkbox",
     "hilfe": "Dann gilt der doppelte Pauschbetrag für beide zusammen."},
    {"name": "notiz", "label": "Notiz", "typ": "textarea"},
]


def kapitalertraege(jahr: str) -> dict[str, Decimal]:
    """Dividenden brutto und realisierte Gewinne im Jahr je Bank (Institut des Depots), aus den Transaktionen."""
    ergebnis: dict[str, Decimal] = {}
    for d in con().execute("SELECT * FROM depot WHERE benutzer = ?", (benutzer(),)):
        bank = (d["institut"] or d["name"]).strip()
        summe = NULL
        for t in con().execute("SELECT betrag FROM transaktion WHERE depot_id = ? AND art = 'dividende' "
                               "AND substr(datum, 1, 4) = ?", (d["id"], jahr)):
            summe += zahl(t["betrag"])
        ende = b.depot_positionen(con(), d["id"], f"{jahr}-12-31")
        anfang = b.depot_positionen(con(), d["id"], f"{int(jahr) - 1}-12-31")
        vorher = {p.wertpapier_id: p.realisiert for p in anfang}
        summe += sum((p.realisiert - vorher.get(p.wertpapier_id, NULL) for p in ende), NULL)
        ergebnis[bank] = ergebnis.get(bank, NULL) + summe
    return ergebnis


@bp.get("/freistellung")
def freistellungen():
    heute = _heute()
    jahr = heute[:4]
    zeilen = con().execute("SELECT * FROM freistellung WHERE benutzer = ? ORDER BY inhaber, gueltig_ab DESC",
                           (benutzer(),)).fetchall()
    gueltig = [z for z in zeilen if z["gueltig_ab"] <= heute and (not z["gueltig_bis"] or z["gueltig_bis"] >= heute)]
    je_person: dict[str, dict] = {}
    for z in gueltig:
        p = je_person.setdefault(z["inhaber"], {"summe": NULL, "gemeinsam": False})
        p["summe"] += zahl(z["betrag"])
        p["gemeinsam"] = p["gemeinsam"] or bool(z["gemeinsam"])
    for p in je_person.values():
        p["hoechst"] = PAUSCHBETRAG["gemeinsam" if p["gemeinsam"] else "einzeln"]
        p["frei"] = p["hoechst"] - p["summe"]
    ertraege = kapitalertraege(jahr)
    verbrauch = []
    for z in gueltig:
        bank = z["institut"].strip().casefold()
        e = sum((w for k, w in ertraege.items() if k.casefold() == bank or bank in k.casefold()), NULL)
        verbrauch.append((z, e))
    return render_template("freistellung.html", zeilen=zeilen, je_person=je_person, verbrauch=verbrauch, jahr=jahr,
                           heute=heute, pauschbetrag=PAUSCHBETRAG)


@bp.route("/freistellung/neu", methods=["GET", "POST"])
def freistellung_neu():
    return bearbeiten("freistellung", FREISTELLUNG_FELDER, "Neuer Freistellungsauftrag", "freistellung")


@bp.route("/freistellung/<int:id_>", methods=["GET", "POST"])
def freistellung_bearbeiten(id_):
    return bearbeiten("freistellung", FREISTELLUNG_FELDER, "Freistellungsauftrag bearbeiten", "freistellung", id_,
                      loeschen_pfad=f"freistellung/{id_}/loeschen")


@bp.post("/freistellung/<int:id_>/loeschen")
def freistellung_loeschen(id_):
    eigen("freistellung", id_)
    con().execute("DELETE FROM freistellung WHERE id = ?", (id_,))
    con().commit()
    flash("Freistellungsauftrag gelöscht.", "ok")
    return weiter("freistellung")


# ---------------------------------------------------------------- Daten aus der Zeit vor der Benutzertrennung

ALTDATEN_TABELLEN = ("konto", "depot", "sachwert", "schuld")


def altdaten_anzahl() -> int:
    return sum(con().execute(f"SELECT COUNT(*) FROM {t} WHERE benutzer = ''").fetchone()[0] for t in ALTDATEN_TABELLEN)


@bp.post("/altdaten/uebernehmen")
def altdaten_uebernehmen():
    if not g.get("ist_admin"):
        abort(403)
    for t in ALTDATEN_TABELLEN:
        con().execute(f"UPDATE {t} SET benutzer = ? WHERE benutzer = ''", (benutzer(),))
    con().execute("UPDATE wertpapier SET angelegt_von = ? WHERE angelegt_von = ''", (benutzer(),))
    con().commit()
    flash("Die Daten aus der Zeit vor der Benutzertrennung gehören jetzt Ihnen.", "ok")
    return weiter()
