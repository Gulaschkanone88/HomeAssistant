"""Interne JSON-Schnittstelle für die Home-Assistant-Integration (und damit die MCP-Werkzeuge).

Erreichbar nur im internen Netz der Add-ons über http://<hostname>:8099/api/v1/... und nur mit dem
Schlüssel, den das Add-on beim Start für die Integration ablegt. Lesen und Eintragen; Ändern und
Löschen bleiben der Weboberfläche vorbehalten (Ausnahme: Betrag, Ende und Aktiv regelmäßiger Posten).

Jede Anfrage außer /status nennt im Kopf X-Vermoegen-Benutzer die HA-Benutzer-ID, für die sie gilt. Die
Integration setzt dort den Benutzer, dem das Gespräch mit dem Assistenten gehört; wer den Schlüssel hat, kann
also jeden Benutzer angeben. Der Schlüssel liegt deshalb nur in der HA-Konfiguration (Dateirechte 600).
"""

import hmac
from datetime import date
from decimal import Decimal

from flask import Blueprint, abort, current_app, g, jsonify, request

from . import BENUTZER_ID, __version__, berechnung as b, darlehen, dienste, regelmaessig
from .geld import Eingabefehler, datum, text_aus, zahl
from .views import (KONTOARTEN, PAUSCHBETRAG, SACHWERTKATEGORIEN, SCHULDKATEGORIEN, TRANSAKTIONSARTEN,
                    VERTRAGSKATEGORIEN,
                    WERTPAPIERARTEN, bilanz, con, kapitalertraege, vertrag_status)

api = Blueprint("schnittstelle", __name__, url_prefix="/api/v1")


def zahl_aus(d) -> float | None:
    if d is None:
        return None
    return float(Decimal(d).quantize(Decimal("0.01")))


def stueck_aus(d) -> float:
    return float(Decimal(d).quantize(Decimal("0.000001")))


@api.before_request
def schluessel_pruefen():
    erwartet = current_app.config.get("API_SCHLUESSEL")
    kopf = request.headers.get("Authorization", "")
    if not erwartet or not kopf.startswith("Bearer ") or not hmac.compare_digest(kopf[7:], erwartet):
        abort(401)
    if request.endpoint == "schnittstelle.status":
        return
    g.benutzer = request.headers.get("X-Vermoegen-Benutzer", "").strip()
    if not BENUTZER_ID.match(g.benutzer):
        abort(400, "Kopf X-Vermoegen-Benutzer mit der HA-Benutzer-ID fehlt.")


@api.errorhandler(Eingabefehler)
def eingabefehler(e):
    return jsonify(fehler=str(e)), 400


@api.errorhandler(400)
@api.errorhandler(401)
@api.errorhandler(404)
def http_fehler(e):
    return jsonify(fehler=e.description if e.code != 401 else "Schlüssel fehlt oder ist falsch"), e.code


def _stichtag() -> str:
    roh = request.args.get("stichtag")
    if not roh:
        return b.heute()
    tag = datum(roh)
    if tag > b.heute():
        raise Eingabefehler("Der Stichtag liegt in der Zukunft.")
    return tag


def _daten() -> dict:
    daten = request.get_json(silent=True)
    if not isinstance(daten, dict):
        raise Eingabefehler("JSON-Objekt erwartet.")
    return daten


def _ja(wert) -> bool:
    return wert is True or str(wert).lower() in ("1", "true", "ja")


# ---------------------------------------------------------------- Lesen

@api.get("/status")
def status():
    zeile = con().execute("SELECT wert FROM einstellung WHERE schluessel = 'letzter_kursabruf'").fetchone()
    return jsonify(version=__version__, heute=b.heute(), letzter_kursabruf=zeile[0] if zeile else None,
                   kursabruf=bool(current_app.config.get("KURSABRUF")))


@api.get("/uebersicht")
def uebersicht():
    stichtag = _stichtag()
    v = b.vermoegen(con(), stichtag, benutzer=g.benutzer)
    return jsonify(
        stichtag=stichtag,
        nettovermoegen=zahl_aus(v.netto),
        summen={"konten": zahl_aus(v.summe_konten), "depots": zahl_aus(v.summe_depots),
                "sachwerte": zahl_aus(v.summe_sachwerte), "schulden": zahl_aus(v.summe_schulden)},
        konten=[{"id": k["id"], "name": k["name"], "art": KONTOARTEN.get(k["art"], k["art"]), "bank": k["institut"],
                 "saldo": zahl_aus(w)} for k, w in v.konten],
        depots=[{"id": d["id"], "name": d["name"], "bank": d["institut"], "marktwert": zahl_aus(w)} for d, w in v.depots],
        sachwerte=[{"id": s["id"], "name": s["name"], "kategorie": SACHWERTKATEGORIEN.get(s["kategorie"], s["kategorie"]),
                    "wert": zahl_aus(w)} for s, w in v.sachwerte],
        schulden=[{"id": s["id"], "name": s["name"], "glaeubiger": s["glaeubiger"],
                   "zinssatz": float(s["zinssatz"]) if s["zinssatz"] else None,
                   "rate": zahl_aus(s["rate"]) if s["rate"] else None, "restschuld": zahl_aus(w)} for s, w in v.schulden],
        bilanz={seite: [{"gruppe": gr, "summe": zahl_aus(sum((w for _, _, w in z), Decimal(0))),
                         "posten": [{"name": n, "betrag": zahl_aus(w)} for n, _, w in z]} for gr, z in teil]
                for seite, teil in zip(("vermoegen", "verbindlichkeiten"), bilanz(v))},
        hinweis="Nur aktive Posten. Beträge in EUR, Schulden positiv angegeben und im Nettovermögen abgezogen. "
                "bilanz: gruppiert, Konten im Minus stehen bei den Verbindlichkeiten.",
    )


@api.get("/konto")
def konto():
    k = dienste.finden(con(), "konto", request.args.get("konto"), "Konto", benutzer=g.benutzer)
    von = datum(request.args["von"]) if request.args.get("von") else f"{date.today().year - 1}-01-01"
    bis = datum(request.args["bis"]) if request.args.get("bis") else b.heute()
    suche = (request.args.get("suche") or "").strip().casefold()
    limit = min(max(request.args.get("limit", 200, type=int), 1), 1000)
    zeilen = con().execute(
        "SELECT * FROM umsatz WHERE konto_id = ? AND datum >= ? AND datum <= ? ORDER BY datum DESC, id DESC",
        (k["id"], von, bis)).fetchall()
    if suche:
        zeilen = [u for u in zeilen if suche in (u["text"] + " " + u["gegenpartei"]).casefold()]
    eingang = sum((Decimal(u["betrag"]) for u in zeilen if Decimal(u["betrag"]) > 0), Decimal(0))
    ausgang = sum((Decimal(u["betrag"]) for u in zeilen if Decimal(u["betrag"]) < 0), Decimal(0))
    return jsonify(
        konto={"id": k["id"], "name": k["name"], "art": KONTOARTEN.get(k["art"], k["art"]), "bank": k["institut"],
               "iban": k["iban"], "aktiv": bool(k["aktiv"]), "anfangsdatum": k["anfangsdatum"],
               "anfangssaldo": zahl_aus(k["anfangssaldo"])},
        saldo_heute=zahl_aus(b.konto_saldo(con(), k, b.heute())),
        saldo_bis=zahl_aus(b.konto_saldo(con(), k, bis)),
        zeitraum={"von": von, "bis": bis, "suche": suche or None},
        anzahl=len(zeilen), summe_eingang=zahl_aus(eingang), summe_ausgang=zahl_aus(ausgang),
        umsaetze=[{"id": u["id"], "datum": u["datum"], "betrag": zahl_aus(u["betrag"]), "text": u["text"],
                   "gegenpartei": u["gegenpartei"], "quelle": u["quelle"],
                   "zaehlt_zum_saldo": u["datum"] > k["anfangsdatum"]} for u in zeilen[:limit]],
        gekuerzt=len(zeilen) > limit,
    )


@api.get("/depot")
def depot():
    d = dienste.finden(con(), "depot", request.args.get("depot"), "Depot", benutzer=g.benutzer)
    stichtag = _stichtag()
    positionen = b.depot_positionen(con(), d["id"], stichtag)
    offen = [p for p in positionen if p.offen]
    limit = min(max(request.args.get("limit", 50, type=int), 0), 1000)
    transaktionen = con().execute(
        """SELECT t.*, w.name, w.isin FROM transaktion t JOIN wertpapier w ON w.id = t.wertpapier_id
           WHERE t.depot_id = ? AND t.datum <= ? ORDER BY t.datum DESC, t.id DESC LIMIT ?""",
        (d["id"], stichtag, limit)).fetchall()
    marktwert = sum((p.marktwert for p in offen), Decimal(0))
    einstand = sum((p.einstand for p in offen), Decimal(0))
    realisiert = sum((p.realisiert for p in positionen), Decimal(0))
    dividenden = sum((p.dividenden for p in positionen), Decimal(0))
    konto = con().execute("SELECT * FROM konto WHERE id = ? AND benutzer = ?",
                          (d["konto_id"], g.benutzer)).fetchone() if d["konto_id"] else None
    cash = b.konto_saldo(con(), konto, stichtag) if konto else None
    return jsonify(
        depot={"id": d["id"], "name": d["name"], "bank": d["institut"], "aktiv": bool(d["aktiv"]),
               "depotnummer": d["depotnummer"] or None, "verrechnungskonto": konto["name"] if konto else None},
        stichtag=stichtag,
        summen={"marktwert": zahl_aus(marktwert), "einstand": zahl_aus(einstand),
                "unrealisiert": zahl_aus(marktwert - einstand),
                "gv_gesamt": zahl_aus(marktwert - einstand + realisiert + dividenden),
                "cash": zahl_aus(cash) if cash is not None else None,
                "realisiert": zahl_aus(sum((p.realisiert for p in positionen), Decimal(0))),
                "dividenden_netto": zahl_aus(sum((p.dividenden for p in positionen), Decimal(0)))},
        positionen=[{
            "wertpapier": p.name, "isin": p.isin, "art": WERTPAPIERARTEN.get(p.art, p.art), "stueck": stueck_aus(p.stueck),
            "einstand": zahl_aus(p.einstand), "kurs": zahl_aus(p.kurs), "kursdatum": p.kursdatum,
            "kurs_aus_transaktion": p.kurs_aus_transaktion, "marktwert": zahl_aus(p.marktwert),
            "gewinn_unrealisiert": zahl_aus(p.unrealisiert),
            "gewinn_prozent": zahl_aus(p.unrealisiert_prozent) if p.unrealisiert_prozent is not None else None,
            "realisiert": zahl_aus(p.realisiert), "dividenden_netto": zahl_aus(p.dividenden),
            "gv_gesamt": zahl_aus(p.unrealisiert + p.realisiert + p.dividenden),
            "anteil_prozent": zahl_aus(p.marktwert / marktwert * 100) if marktwert else None,
            "warnungen": p.warnungen,
        } for p in offen],
        verkaufte_positionen=[{"wertpapier": p.name, "isin": p.isin, "realisiert": zahl_aus(p.realisiert),
                               "dividenden_netto": zahl_aus(p.dividenden)} for p in positionen if not p.offen],
        letzte_transaktionen=[{
            "id": t["id"], "datum": t["datum"], "art": TRANSAKTIONSARTEN.get(t["art"], t["art"]), "wertpapier": t["name"],
            "isin": t["isin"], "stueck": stueck_aus(t["stueck"]), "kurs": zahl_aus(t["kurs"]),
            "betrag": zahl_aus(t["betrag"]), "gebuehren": zahl_aus(t["gebuehren"]), "steuern": zahl_aus(t["steuern"]),
        } for t in transaktionen],
        hinweis="Einstand nach Durchschnittskosten inkl. Kaufgebühren; keine steuerliche Rechnung (dort gilt FIFO).",
    )


@api.get("/wertpapiere")
def wertpapiere():
    ergebnis = []
    for w in con().execute("SELECT * FROM wertpapier WHERE " + dienste.SICHTBARE_WERTPAPIERE + " ORDER BY name",
                           {"benutzer": g.benutzer}):
        kurs, kursdatum = b.letzter_kurs(con(), w["id"], b.heute())
        ergebnis.append({"id": w["id"], "name": w["name"], "isin": w["isin"], "symbol": w["symbol"],
                         "art": WERTPAPIERARTEN.get(w["art"], w["art"]), "kurs": zahl_aus(kurs), "kursdatum": kursdatum,
                         "abruffehler": w["letzter_abruf_fehler"] or None})
    return jsonify(wertpapiere=ergebnis)


@api.get("/posten")
def posten():
    """Sachwerte und Schulden mit ihren Einträgen."""
    sachwerte = []
    for s in con().execute("SELECT * FROM sachwert WHERE benutzer = ? ORDER BY aktiv DESC, name", (g.benutzer,)):
        sachwerte.append({"id": s["id"], "name": s["name"], "aktiv": bool(s["aktiv"]),
                          "kategorie": SACHWERTKATEGORIEN.get(s["kategorie"], s["kategorie"]), "notiz": s["notiz"],
                          "gekauft_am": s["anschaffung_datum"] or None,
                          "kaufpreis": zahl_aus(s["anschaffung_preis"]) if s["anschaffung_preis"] else None,
                          "nutzung": s["nutzung"] or None, "adresse": s["adresse"] or None,
                          "grundbuch": s["grundbuch"] or None, "abteilung2": s["abteilung2"] or None,
                          "abteilung3": s["abteilung3"] or None,
                          "darlehen": [x["name"] for x in con().execute(
                              "SELECT name FROM schuld WHERE sachwert_id = ? AND benutzer = ?", (s["id"], g.benutzer))],
                          "wert": zahl_aus(b.sachwert_wert(con(), s["id"], b.heute())),
                          "bewertungen": [{"datum": x["datum"], "wert": zahl_aus(x["wert"]), "notiz": x["notiz"]}
                                          for x in con().execute("SELECT * FROM bewertung WHERE sachwert_id = ? "
                                                                 "ORDER BY datum DESC LIMIT 20", (s["id"],))]})
    schulden = []
    for s in con().execute("SELECT * FROM schuld WHERE benutzer = ? ORDER BY aktiv DESC, name", (g.benutzer,)):
        stand, berechnet_ab = b.schuld_stand(con(), s, b.heute(), mit_herkunft=True)
        d = _schuld_daten(s, stand, berechnet_ab)
        d["ereignisse"] = [{"datum": x["datum"], "art": x["art"], "betrag": zahl_aus(x["betrag"]), "notiz": x["notiz"]}
                           for x in con().execute("SELECT * FROM restschuld WHERE schuld_id = ? "
                                                  "ORDER BY datum DESC, id DESC LIMIT 30", (s["id"],))]
        schulden.append(d)
    return jsonify(sachwerte=sachwerte, schulden=schulden,
                   hinweis="berechnet_ab: Restschuld ab diesem Saldoabgleich taggenau berechnet. Tilgungsplan: vermoegen_tilgungsplan.")



def _schuld_daten(s, stand, berechnet_ab) -> dict:
    return {"id": s["id"], "name": s["name"], "aktiv": bool(s["aktiv"]), "art": s["kategorie"],
            "glaeubiger": s["glaeubiger"], "vertragsnr": s["vertragsnr"], "beginn": s["beginn"],
            "darlehensbetrag": zahl_aus(s["ursprungsbetrag"]),
            "zinssatz": float(s["zinssatz"]) if s["zinssatz"] else None,
            "rate": zahl_aus(s["rate"]) if s["rate"] else None, "erste_rate": s["erste_rate"] or None,
            "zinsmethode": s["zinsmethode"], "zins_fest_bis": s["zins_fest_bis"] or None,
            "sachwert_id": s["sachwert_id"], "sicherheit": s["sicherheit"] or None,
            "restschuld": zahl_aus(stand), "berechnet_ab": berechnet_ab}


@api.get("/verlauf")
def verlauf():
    bereich = request.args.get("bereich", "gesamt")
    monate = request.args.get("monate", 24, type=int)
    monate = None if monate <= 0 else min(monate, 240)
    name = request.args.get("name")
    if bereich == "gesamt":
        punkte = [{"datum": v.stichtag, "netto": zahl_aus(v.netto), "konten": zahl_aus(v.summe_konten),
                   "depots": zahl_aus(v.summe_depots), "sachwerte": zahl_aus(v.summe_sachwerte),
                   "schulden": zahl_aus(v.summe_schulden)} for v in b.verlauf_gesamt(con(), monate, benutzer=g.benutzer)]
    elif bereich == "konto":
        k = dienste.finden(con(), "konto", name, "Konto", benutzer=g.benutzer)
        punkte = [{"datum": d, "saldo": zahl_aus(w)} for d, w in b.konto_verlauf(con(), k, monate)]
    elif bereich == "depot":
        d = dienste.finden(con(), "depot", name, "Depot", benutzer=g.benutzer)
        punkte = [{"datum": t, "marktwert": zahl_aus(m), "einstand": zahl_aus(e)}
                  for t, m, e in b.depot_verlauf(con(), d["id"], monate)]
    elif bereich == "sachwert":
        s = dienste.finden(con(), "sachwert", name, "Sachwert", benutzer=g.benutzer)
        punkte = [{"datum": d, "wert": zahl_aus(w)} for d, w in b.sachwert_verlauf(con(), s["id"], monate)]
    elif bereich == "schuld":
        s = dienste.finden(con(), "schuld", name, "Schuld", benutzer=g.benutzer)
        punkte = [{"datum": d, "restschuld": zahl_aus(w)} for d, w in b.schuld_verlauf(con(), s, monate)]
    elif bereich == "wertpapier":
        zeile = con().execute(
            "SELECT * FROM wertpapier WHERE (isin = :isin OR name LIKE :name) AND " + dienste.SICHTBARE_WERTPAPIERE
            + " ORDER BY id LIMIT 1", {"isin": (name or "").upper(), "name": f"%{name}%", "benutzer": g.benutzer},
        ).fetchone() if name else None
        if not zeile:
            raise Eingabefehler("Wertpapier über ISIN oder Namen angeben.")
        kurse = b.kurs_verlauf(con(), zeile["id"], monate)
        # Tageskurse auf Monatsenden verdichten, sonst wird die Antwort zu groß
        je_monat = {}
        for d, k in kurse:
            je_monat[d[:7]] = (d, k)
        punkte = [{"datum": d, "kurs": zahl_aus(k)} for d, k in je_monat.values()]
    else:
        raise Eingabefehler("bereich: gesamt, konto, depot, wertpapier, sachwert oder schuld")
    return jsonify(bereich=bereich, monate=monate, punkte=punkte,
                   hinweis="Werte an Monatsenden und heute; Wertpapiere: letzter Kurs je Monat.")


# ---------------------------------------------------------------- Eintragen

@api.post("/umsatz")
def umsatz():
    daten = _daten()
    k = dienste.finden(con(), "konto", daten.get("konto"), "Konto", benutzer=g.benutzer)
    nr = dienste.umsatz(con(), k["id"], daten.get("datum") or b.heute(), daten.get("betrag"), daten.get("text"),
                        daten.get("gegenpartei"), doppelt_erlaubt=_ja(daten.get("trotzdem")))
    return jsonify(gespeichert=True, umsatz_id=nr, konto=k["name"],
                   saldo_heute=zahl_aus(b.konto_saldo(con(), k, b.heute()))), 201


@api.post("/saldo")
def saldo():
    daten = _daten()
    k = dienste.finden(con(), "konto", daten.get("konto"), "Konto", benutzer=g.benutzer)
    differenz = dienste.saldo_abgleichen(con(), k, daten.get("datum") or b.heute(), daten.get("saldo"))
    return jsonify(gespeichert=differenz != 0, konto=k["name"], korrektur=zahl_aus(differenz),
                   saldo_heute=zahl_aus(b.konto_saldo(con(), k, b.heute())))


@api.post("/transaktion")
def transaktion():
    daten = _daten()
    d = dienste.finden(con(), "depot", daten.get("depot"), "Depot", benutzer=g.benutzer)
    nr, wp, neu = dienste.transaktion(
        con(), d["id"], daten.get("art"), daten.get("datum") or b.heute(), daten.get("isin"), daten.get("name") or "",
        daten.get("stueck"), daten.get("kurs"), daten.get("betrag"), daten.get("gebuehren"), daten.get("steuern"),
        daten.get("notiz") or "", benutzer=g.benutzer, doppelt_erlaubt=_ja(daten.get("trotzdem")))
    if neu:
        g.setdefault("neue_wertpapiere", []).append(wp)
    position = next((p for p in b.depot_positionen(con(), d["id"], b.heute()) if p.wertpapier_id == wp), None)
    return jsonify(gespeichert=True, transaktion_id=nr, depot=d["name"], wertpapier_neu_angelegt=neu,
                   bestand_stueck=stueck_aus(position.stueck) if position else 0,
                   hinweis="Kurse für das neue Wertpapier werden im Hintergrund abgerufen." if neu else None), 201


@api.post("/kurs")
def kurs():
    daten = _daten()
    zeile = con().execute("SELECT * FROM wertpapier WHERE isin = :isin AND " + dienste.SICHTBARE_WERTPAPIERE,
                          {"isin": (daten.get("isin") or "").upper().replace(" ", ""), "benutzer": g.benutzer}).fetchone()
    if not zeile:
        raise Eingabefehler("Wertpapier mit dieser ISIN nicht in Ihren Depots; es entsteht mit der ersten Transaktion.")
    dienste.kurs(con(), zeile["id"], daten.get("datum") or b.heute(), daten.get("kurs"))
    return jsonify(gespeichert=True, wertpapier=zeile["name"]), 201


@api.post("/bewertung")
def bewertung():
    daten = _daten()
    s = dienste.finden(con(), "sachwert", daten.get("sachwert"), "Sachwert", benutzer=g.benutzer)
    dienste.bewertung(con(), s["id"], daten.get("datum") or b.heute(), daten.get("wert"), daten.get("notiz") or "")
    return jsonify(gespeichert=True, sachwert=s["name"], wert_heute=zahl_aus(b.sachwert_wert(con(), s["id"], b.heute()))), 201


@api.post("/restschuld")
def restschuld():
    daten = _daten()
    s = dienste.finden(con(), "schuld", daten.get("schuld"), "Schuld", benutzer=g.benutzer)
    betrag = daten.get("restschuld", daten.get("betrag"))
    dienste.restschuld(con(), s["id"], daten.get("datum") or b.heute(), betrag, daten.get("notiz") or "",
                       daten.get("art") or "saldo")
    return jsonify(gespeichert=True, schuld=s["name"], art=daten.get("art") or "saldo",
                   restschuld_heute=zahl_aus(b.schuld_stand(con(), s, b.heute()))), 201


@api.get("/tilgungsplan")
def tilgungsplan():
    s = dienste.finden(con(), "schuld", request.args.get("name"), "Schuld", benutzer=g.benutzer)
    zeilen = b.schuld_plan(con(), s)
    heute = b.heute()
    k = darlehen.kennzahlen(s, zeilen, heute)
    jahr = request.args.get("jahr", "")
    return jsonify(
        schuld=_schuld_daten(s, k.stand, k.berechnet_ab),
        heute={"restschuld": zahl_aus(k.stand), "rate": zahl_aus(k.rate), "zinssatz": float(k.zinssatz),
               "ausgezahlt": zahl_aus(k.ausgezahlt), "zinsen_bisher": zahl_aus(k.zinsen_bisher),
               "zinsen_noch": zahl_aus(k.zinsen_rest), f"zinsen_{heute[:4]}": zahl_aus(k.zinsen_jahr),
               f"tilgung_{heute[:4]}": zahl_aus(k.tilgung_jahr)},
        voraussichtlich_getilgt=k.ende,
        restschuld_ende_zinsbindung=zahl_aus(k.stand_zinsbindung) if k.stand_zinsbindung is not None else None,
        jahre=[{k2: (zahl_aus(v) if k2 != "jahr" else v) for k2, v in j.items()} for j in darlehen.jahresuebersicht(zeilen)],
        buchungen=[{"datum": z.datum, "text": z.text, "zinssatz": float(z.zinssatz), "zinsen": zahl_aus(z.zins),
                    "tilgung": zahl_aus(z.tilgung), "zahlung": zahl_aus(z.zahlung), "stand": zahl_aus(z.stand)}
                   for z in zeilen if z.datum[:4] == str(jahr)] if jahr else None,
        hinweis="Zinsen taggenau nach Zinsmethode, Rate am Zahltag; nach dem letzten Saldoabgleich berechnet.",
    )


# ---------------------------------------------------------------- Regelmäßige Einnahmen und Ausgaben

def _regelmaessig_aus(e, heute: str) -> dict:
    naechste = regelmaessig.faelligkeiten(e, heute, regelmaessig.zwoelf_monate(heute))
    return {"id": e["id"], "name": e["name"], "art": e["art"], "betrag": zahl_aus(e["betrag"]),
            "rhythmus_monate": e["rhythmus"], "rhythmus": regelmaessig.RHYTHMEN.get(e["rhythmus"]),
            "erste": e["erste"], "ende": e["ende"] or None, "aktiv": bool(e["aktiv"]),
            "kategorie": e["kategorie"], "kategorie_name": regelmaessig.KATEGORIEN.get(e["kategorie"]),
            "konto": e["konto_name"], "notiz": e["notiz"], "je_monat": zahl_aus(regelmaessig.je_monat(e)),
            "naechste_faelligkeit": naechste[0] if naechste else None,
            "variabel": bool(regelmaessig._feld(e, "variabel")),
            "automatisch": bool(regelmaessig._feld(e, "automatisch", False)),
            "quelle": regelmaessig._feld(e, "quelle", "") or None}


@api.get("/regelmaessig")
def regelmaessig_lesen():
    heute = b.heute()
    liste = list(regelmaessig.eintraege(con(), g.benutzer)) + regelmaessig.automatische(con(), g.benutzer, heute)
    a = regelmaessig.auswerten(liste, heute)
    return jsonify(
        auswertung={"einnahmen_je_monat": zahl_aus(a.einnahmen), "ausgaben_je_monat": zahl_aus(a.ausgaben),
                    "ueberschuss_je_monat": zahl_aus(a.ueberschuss), "sparen_je_monat": zahl_aus(a.sparen),
                    "variable_ausgaben_je_monat": zahl_aus(a.aus_variabel),
                    "verbleibt_vor_variablen": zahl_aus(a.verbleibt_regelmaessig),
                    "kreditraten_je_monat": zahl_aus(a.tilgung),
                    "sparquote_prozent": zahl_aus(a.sparquote) if a.sparquote is not None else None},
        nach_kategorie=[{"art": art, "kategorie": k, "kategorie_name": regelmaessig.KATEGORIEN.get(k),
                         "je_monat": zahl_aus(w)} for art, k, w in regelmaessig.nach_kategorie(liste, heute)],
        posten=[_regelmaessig_aus(e, heute) for e in liste],
        faellig_60_tage=[{"datum": tag, "name": e["name"], "art": e["art"], "betrag": zahl_aus(e["betrag"])}
                         for tag, e in regelmaessig.naechste(liste, 60, heute)],
        prognose_konten=[{"datum": d, "summe_konten": zahl_aus(w)}
                         for d, w in regelmaessig.prognose(con(), liste, g.benutzer, 12, heute)],
        kategorien=regelmaessig.KATEGORIEN,
        hinweis="Geplante Posten, nichts davon ist gebucht. Monatswerte: Durchschnitt der nächsten zwölf Monate. "
                "Sparquote: (Sparposten + Überschuss) / Einnahmen. Prognose: aktive Konten heute plus Fälligkeiten. "
                "automatisch: Darlehensraten, Dividenden (Ø 12 Monate) und Vertragsbeiträge, ändern nur an der "
                "Quelle. variabel: geschätzte Pauschale.",
    )


@api.post("/regelmaessig")
def regelmaessig_anlegen():
    daten = _daten()
    konto_id = None
    if daten.get("konto"):
        konto_id = dienste.finden(con(), "konto", daten.get("konto"), "Konto", benutzer=g.benutzer)["id"]
    sachwert_id = None
    if daten.get("sachwert"):
        sachwert_id = dienste.finden(con(), "sachwert", daten.get("sachwert"), "Sachwert", benutzer=g.benutzer)["id"]
    werte = {k: daten.get(k) for k in ("name", "art", "betrag", "rhythmus", "erste", "ende", "kategorie", "notiz",
                                       "variabel")}
    nr = regelmaessig.anlegen(con(), g.benutzer, werte, konto_id, sachwert_id)
    e = next(x for x in regelmaessig.eintraege(con(), g.benutzer) if x["id"] == nr)
    return jsonify(gespeichert=True, posten=_regelmaessig_aus(e, b.heute())), 201


@api.post("/regelmaessig/aendern")
def regelmaessig_aendern():
    daten = _daten()
    e = dienste.finden(con(), "wiederkehrend", daten.get("posten"), "Posten", benutzer=g.benutzer)
    aktiv = None if daten.get("aktiv") is None else _ja(daten.get("aktiv"))
    ergebnis = regelmaessig.aendern(con(), e, betrag=daten.get("betrag"), ende=daten.get("ende"), aktiv=aktiv,
                                    ab=daten.get("ab"))
    liste = regelmaessig.eintraege(con(), g.benutzer)
    betroffen = [x for x in liste if x["id"] in (e["id"], ergebnis["nachfolger_id"])]
    return jsonify(gespeichert=True, geaendert=ergebnis["geaendert"], posten=[_regelmaessig_aus(x, b.heute())
                                                                            for x in betroffen])


# ---------------------------------------------------------------- Verträge und Freistellungsaufträge

@api.get("/vertraege")
def vertraege_lesen():
    heute = b.heute()
    vertraege = []
    for v in con().execute("SELECT v.*, k.name AS konto_name FROM vertrag v LEFT JOIN konto k ON k.id = v.konto_id "
                           "WHERE v.benutzer = ? ORDER BY v.kategorie, v.name", (g.benutzer,)):
        beitrag = v["beitrag"]
        vertraege.append({
            "id": v["id"], "name": v["name"], "kategorie": v["kategorie"],
            "kategorie_name": VERTRAGSKATEGORIEN.get(v["kategorie"]), "partner": v["partner"] or None,
            "vertragsnr": v["vertragsnr"] or None, "beginn": v["beginn"] or None, "ende": v["ende"] or None,
            "kuendigungsfrist": v["kuendigungsfrist"] or None, "gekuendigt_zum": v["gekuendigt_zum"] or None,
            "status": vertrag_status(v, heute), "beitrag": zahl_aus(beitrag) if beitrag else None,
            "rhythmus_monate": v["rhythmus"],
            "jahresbeitrag": zahl_aus(Decimal(beitrag) * 12 / max(int(v["rhythmus"] or 12), 1)) if beitrag else None,
            "versicherungssumme": zahl_aus(v["versicherungssumme"]) if v["versicherungssumme"] else None,
            "selbstbeteiligung": zahl_aus(v["selbstbeteiligung"]) if v["selbstbeteiligung"] else None,
            "konto": v["konto_name"], "notiz": v["notiz"] or None})
    fsa = [{"id": f["id"], "inhaber": f["inhaber"], "bank": f["institut"], "betrag": zahl_aus(f["betrag"]),
            "gueltig_ab": f["gueltig_ab"], "gueltig_bis": f["gueltig_bis"] or None, "gemeinsam": bool(f["gemeinsam"])}
           for f in con().execute("SELECT * FROM freistellung WHERE benutzer = ? ORDER BY inhaber", (g.benutzer,))]
    return jsonify(
        vertraege=vertraege, kategorien=VERTRAGSKATEGORIEN, freistellungsauftraege=fsa,
        kapitalertraege_dieses_jahr={k: zahl_aus(w) for k, w in kapitalertraege(heute[:4]).items()},
        sparer_pauschbetrag={k: zahl_aus(w) for k, w in PAUSCHBETRAG.items()},
        hinweis="Beiträge laufender Verträge zählen unter Regelmäßig als Ausgabe. Kapitalerträge: Dividenden "
                "brutto und realisierte Kursgewinne je Bank des Depots, ohne Zinsen und Teilfreistellung.",
    )


@api.post("/vertrag")
def vertrag_anlegen():
    daten = _daten()
    name = str(daten.get("name") or "").strip()[:200]
    if not name:
        raise Eingabefehler("Bezeichnung fehlt.")
    kategorie = str(daten.get("kategorie") or "sonstiges")
    if kategorie not in VERTRAGSKATEGORIEN:
        raise Eingabefehler("Kategorie muss eine von " + ", ".join(VERTRAGSKATEGORIEN) + " sein.")
    werte = {"benutzer": g.benutzer, "name": name, "kategorie": kategorie}
    for feld_ in ("partner", "vertragsnr", "kuendigungsfrist", "notiz"):
        werte[feld_] = str(daten.get(feld_) or "").strip()[:500]
    for feld_ in ("beginn", "ende", "gekuendigt_zum", "faellig"):
        werte[feld_] = datum(daten[feld_]) if daten.get(feld_) else ""
    for feld_ in ("beitrag", "versicherungssumme", "selbstbeteiligung"):
        werte[feld_] = text_aus(abs(zahl(daten[feld_]))) if daten.get(feld_) not in (None, "") else ""
    rhythmus = int(daten.get("rhythmus") or 12)
    if rhythmus not in regelmaessig.RHYTHMEN:
        raise Eingabefehler("Rhythmus in Monaten angeben (1, 2, 3, 6 oder 12).")
    werte["rhythmus"] = rhythmus
    werte["konto_id"] = (dienste.finden(con(), "konto", daten.get("konto"), "Konto", benutzer=g.benutzer)["id"]
                         if daten.get("konto") else None)
    if werte["ende"] and werte["beginn"] and werte["ende"] < werte["beginn"]:
        raise Eingabefehler("Das Vertragsende liegt vor dem Beginn.")
    doppelt = con().execute("SELECT id FROM vertrag WHERE benutzer = ? AND lower(name) = lower(?) AND partner = ? "
                            "AND erloschen = 0", (g.benutzer, name, werte["partner"])).fetchone()
    if doppelt and not _ja(daten.get("trotzdem")):
        raise Eingabefehler(f"Einen laufenden Vertrag „{name}“ bei diesem Partner gibt es schon (Nr. {doppelt['id']}); "
                            "mit trotzdem=true ein zweites Mal anlegen.")
    spalten = list(werte)
    cur = con().execute(f"INSERT INTO vertrag ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})",
                        [werte[x] for x in spalten])
    con().commit()
    return jsonify(gespeichert=True, id=cur.lastrowid, name=name), 201


# ---------------------------------------------------------------- Darlehen und Freistellungsaufträge anlegen

def _text_feld(daten, name, laenge=300) -> str:
    return str(daten.get(name) or "").strip()[:laenge]


def _datum_feld(daten, name) -> str:
    return datum(daten[name]) if daten.get(name) else ""


def _betrag_feld(daten, name, *, pflicht=False) -> str:
    if daten.get(name) in (None, ""):
        if pflicht:
            raise Eingabefehler(f"{name} fehlt.")
        return ""
    return text_aus(abs(zahl(daten[name])))


@api.post("/darlehen")
def darlehen_anlegen():
    daten = _daten()
    name = _text_feld(daten, "name", 200)
    if not name:
        raise Eingabefehler("Bezeichnung fehlt.")
    kategorie = _text_feld(daten, "art") or "sonstiges"
    if kategorie not in SCHULDKATEGORIEN:
        raise Eingabefehler("Art muss eine von " + ", ".join(SCHULDKATEGORIEN) + " sein.")
    methode = _text_feld(daten, "zinsmethode") or "30/360"
    if methode not in darlehen.ZINSMETHODEN:
        raise Eingabefehler("Zinsmethode muss eine von " + ", ".join(darlehen.ZINSMETHODEN) + " sein.")
    if not daten.get("beginn"):
        raise Eingabefehler("beginn fehlt.")
    werte = {
        "benutzer": g.benutzer, "name": name, "kategorie": kategorie, "glaeubiger": _text_feld(daten, "glaeubiger"),
        "vertragsnr": _text_feld(daten, "vertragsnr"), "beginn": datum(daten["beginn"]),
        "ursprungsbetrag": _betrag_feld(daten, "betrag", pflicht=True), "zinssatz": _betrag_feld(daten, "zinssatz"),
        "rate": _betrag_feld(daten, "rate"), "erste_rate": _datum_feld(daten, "erste_rate"),
        "zinsmethode": methode, "zins_fest_bis": _datum_feld(daten, "zins_fest_bis"),
        "sicherheit": _text_feld(daten, "sicherheit"), "sicherheit_betrag": _betrag_feld(daten, "sicherheit_betrag"),
        "in_regelmaessig": 0 if daten.get("in_regelmaessig") is False else 1,
        "notiz": _text_feld(daten, "notiz", 2000), "aktiv": 1,
    }
    if zahl(werte["ursprungsbetrag"]) == 0:
        raise Eingabefehler("Der Darlehensbetrag darf nicht null sein.")
    if werte["zinssatz"] and zahl(werte["zinssatz"]) > 30:
        raise Eingabefehler("Sollzins bitte in Prozent angeben, z. B. 2,38.")
    if werte["erste_rate"] and werte["erste_rate"] < werte["beginn"]:
        raise Eingabefehler("Die erste Rate liegt vor dem Beginn.")
    werte["sachwert_id"] = (dienste.finden(con(), "sachwert", daten["sachwert"], "Sachwert", benutzer=g.benutzer)["id"]
                            if daten.get("sachwert") else None)
    doppelt = con().execute("SELECT id FROM schuld WHERE benutzer = ? AND lower(name) = lower(?)",
                            (g.benutzer, name)).fetchone()
    if doppelt and not _ja(daten.get("trotzdem")):
        raise Eingabefehler(f"Ein Darlehen „{name}“ gibt es schon (Nr. {doppelt['id']}); mit trotzdem=true ein "
                            "zweites anlegen.")
    spalten = list(werte)
    cur = con().execute(f"INSERT INTO schuld ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})",
                        [werte[x] for x in spalten])
    con().commit()
    s = con().execute("SELECT * FROM schuld WHERE id = ?", (cur.lastrowid,)).fetchone()
    stand, ab = b.schuld_stand(con(), s, b.heute(), mit_herkunft=True)
    return jsonify(gespeichert=True, schuld=_schuld_daten(s, stand, ab),
                   hinweis="Teilauszahlungen, Saldoabgleiche, Zins- und Ratenänderungen mit "
                           "vermoegen_restschuld_eintragen ergänzen; ohne Auszahlung gilt der Betrag am Beginn "
                           "als ausgezahlt."), 201


@api.post("/freistellung")
def freistellung_anlegen():
    daten = _daten()
    inhaber, institut = _text_feld(daten, "inhaber", 200), _text_feld(daten, "bank", 200)
    if not inhaber or not institut:
        raise Eingabefehler("inhaber und bank angeben.")
    gemeinsam = 1 if _ja(daten.get("gemeinsam")) else 0
    werte = {"benutzer": g.benutzer, "inhaber": inhaber, "institut": institut,
             "betrag": _betrag_feld(daten, "betrag", pflicht=True),
             "gueltig_ab": datum(daten.get("gueltig_ab") or b.heute()),
             "gueltig_bis": _datum_feld(daten, "gueltig_bis"), "gemeinsam": gemeinsam,
             "notiz": _text_feld(daten, "notiz", 1000)}
    if werte["gueltig_bis"] and werte["gueltig_bis"] < werte["gueltig_ab"]:
        raise Eingabefehler("gueltig_bis liegt vor gueltig_ab.")
    doppelt = con().execute(
        "SELECT id FROM freistellung WHERE benutzer = ? AND lower(inhaber) = lower(?) AND lower(institut) = lower(?) "
        "AND (gueltig_bis = '' OR gueltig_bis >= ?)", (g.benutzer, inhaber, institut, werte["gueltig_ab"])).fetchone()
    if doppelt and not _ja(daten.get("trotzdem")):
        raise Eingabefehler(f"Für {inhaber} bei {institut} gibt es schon einen gültigen Auftrag (Nr. {doppelt['id']}); "
                            "den alten in der Oberfläche beenden oder mit trotzdem=true zusätzlich anlegen.")
    spalten = list(werte)
    cur = con().execute(f"INSERT INTO freistellung ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})",
                        [werte[x] for x in spalten])
    con().commit()
    heute = b.heute()
    summe = sum((zahl(r["betrag"]) for r in con().execute(
        "SELECT betrag FROM freistellung WHERE benutzer = ? AND lower(inhaber) = lower(?) AND gueltig_ab <= ? "
        "AND (gueltig_bis = '' OR gueltig_bis >= ?)", (g.benutzer, inhaber, heute, heute))), Decimal(0))
    hoechst = PAUSCHBETRAG["gemeinsam" if gemeinsam else "einzeln"]
    return jsonify(gespeichert=True, id=cur.lastrowid, summe_heute_gueltig=zahl_aus(summe),
                   sparer_pauschbetrag=zahl_aus(hoechst),
                   warnung=(f"Summe {zahl_aus(summe)} € übersteigt den Pauschbetrag von {zahl_aus(hoechst)} €."
                            if summe > hoechst else None)), 201
