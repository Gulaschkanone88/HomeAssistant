import json

import pytest
from conftest import ANDERER, BENUTZER


@pytest.fixture
def api(client, app):
    schluessel = app.config["API_SCHLUESSEL"]

    def aufruf(methode, pfad, **kw):
        kw.setdefault("headers", {"Authorization": f"Bearer {schluessel}", "X-Vermoegen-Benutzer": BENUTZER})
        r = getattr(client, methode)(f"/api/v1/{pfad}", **kw)
        return r.status_code, r.get_json()
    return aufruf


def test_ohne_schluessel(client, app):
    assert client.get("/api/v1/status").status_code == 401
    assert client.get("/api/v1/status", headers={"Authorization": "Bearer falsch"}).status_code == 401
    # IP-Sperre der Weboberfläche gilt nicht für die Schnittstelle, der Schlüssel schon
    app.config["ERLAUBTE_IP"] = "172.30.32.2"
    r = client.get("/api/v1/status", headers={"Authorization": f"Bearer {app.config['API_SCHLUESSEL']}"},
                   environ_base={"REMOTE_ADDR": "172.30.32.1"})
    assert r.status_code == 200 and r.get_json()["version"]
    assert client.get("/", environ_base={"REMOTE_ADDR": "172.30.32.1"}).status_code == 403


def test_ablauf_lesen_und_eintragen(client, api):
    p = lambda pfad, **d: client.post(pfad, data={"csrf": client.csrf, **d})
    p("/konten/neu", name="Girokonto", art="giro", anfangsdatum="2025-01-31", anfangssaldo="1000", aktiv="1")
    p("/konten/neu", name="Tagesgeld", art="tagesgeld", anfangsdatum="2025-01-31", anfangssaldo="5000", aktiv="1")
    p("/depots/neu", name="Broker", aktiv="1")
    p("/sachwerte/neu", name="Auto", kategorie="fahrzeug", aktiv="1")
    p("/schulden/neu", name="Autokredit", beginn="2025-01-01", ursprungsbetrag="10000", aktiv="1")

    status, antwort = api("post", "umsatz", json={"konto": "giro", "datum": "2025-02-03", "betrag": "-49,99",
                                                   "text": "Strom", "gegenpartei": "Stadtwerke"})
    assert status == 201 and antwort["konto"] == "Girokonto"
    status, antwort = api("post", "umsatz", json={"konto": "giro", "datum": "2025-02-03", "betrag": -49.99,
                                                   "text": "Strom"})
    assert status == 400 and "schon eingetragen" in antwort["fehler"]
    status, _ = api("post", "umsatz", json={"konto": "giro", "datum": "2025-02-03", "betrag": -49.99, "text": "Strom",
                                             "trotzdem": True})
    assert status == 201
    status, antwort = api("post", "umsatz", json={"konto": "g", "betrag": 1})
    assert status == 400 and "nicht eindeutig" in antwort["fehler"]
    status, antwort = api("post", "umsatz", json={"konto": "Sparbuch", "betrag": 1})
    assert status == 400 and "nicht gefunden" in antwort["fehler"]

    status, antwort = api("post", "transaktion", json={"art": "kauf", "isin": "IE00B4L5Y983", "name": "MSCI World",
                                                        "datum": "2025-02-10", "stueck": 2.5, "kurs": 100, "gebuehren": 1})
    assert status == 201 and antwort["wertpapier_neu_angelegt"] and antwort["bestand_stueck"] == 2.5
    status, antwort = api("post", "transaktion", json={"art": "verkauf", "isin": "IE00B4L5Y983", "stueck": 3, "kurs": 1})
    assert status == 400 and "nur 2.5 Stück" in antwort["fehler"]
    assert api("post", "kurs", json={"isin": "ie00b4l5y983", "datum": "2025-03-01", "kurs": "110"})[0] == 201
    assert api("post", "bewertung", json={"sachwert": "Auto", "datum": "2025-02-01", "wert": 12000})[0] == 201
    status, antwort = api("post", "restschuld", json={"schuld": "Autokredit", "datum": "2025-03-01", "restschuld": 9000})
    assert status == 201 and antwort["restschuld_heute"] == 9000
    status, antwort = api("post", "saldo", json={"konto": "Tagesgeld", "datum": "2025-03-01", "saldo": "5100"})
    assert antwort["korrektur"] == 100

    status, u = api("get", "uebersicht?stichtag=2025-03-31")
    assert status == 200
    assert u["summen"] == {"konten": 1000 - 99.98 + 5100, "depots": 275.0, "sachwerte": 12000.0, "schulden": 9000.0}
    assert u["nettovermoegen"] == pytest.approx(1000 - 99.98 + 5100 + 275 + 12000 - 9000)

    status, k = api("get", "konto?konto=Girokonto&von=2025-01-01&suche=strom")
    assert k["anzahl"] == 2 and k["summe_ausgang"] == -99.98 and k["saldo_heute"] == 900.02

    status, d = api("get", "depot?stichtag=2025-03-31")
    (pos,) = d["positionen"]
    assert pos["einstand"] == 251.0 and pos["marktwert"] == 275.0 and pos["kurs"] == 110.0 and pos["anteil_prozent"] == 100

    status, v = api("get", "verlauf?bereich=schuld&name=Autokredit&monate=0")
    assert v["punkte"][0]["restschuld"] == 10000 and v["punkte"][-1]["restschuld"] == 9000
    status, v = api("get", "verlauf?bereich=wertpapier&name=IE00B4L5Y983&monate=0")
    assert v["punkte"] == [{"datum": "2025-03-01", "kurs": 110.0}]
    status, v = api("get", "verlauf?bereich=quatsch")
    assert status == 400
    status, posten = api("get", "posten")
    ereignis = posten["schulden"][0]["ereignisse"][0]
    assert ereignis["art"] == "saldo" and ereignis["betrag"] == 9000
    status, plan = api("get", f"tilgungsplan?name={posten['schulden'][0]['name']}")
    assert status == 200 and plan["heute"]["restschuld"] == posten["schulden"][0]["restschuld"]
    assert plan["jahre"] and plan["buchungen"] is None
    assert api("get", "wertpapiere")[1]["wertpapiere"][0]["symbol"] == ""


def test_kaputte_eingaben(api):
    status, antwort = api("post", "umsatz", data="kein json")
    assert status == 400 and "JSON" in antwort["fehler"]
    status, antwort = api("post", "umsatz", json=[1, 2])
    assert status == 400
    status, antwort = api("get", "uebersicht?stichtag=2999-01-01")
    assert status == 400 and "Zukunft" in antwort["fehler"]


def test_benutzer_pflicht_und_getrennt(client, anderer, app, api):
    schluessel = app.config["API_SCHLUESSEL"]
    client.post("/konten/neu", data={"csrf": client.csrf, "name": "Girokonto", "art": "giro",
                                     "anfangsdatum": "2025-01-31", "anfangssaldo": "1000", "aktiv": "1"})
    ohne = client.get("/api/v1/uebersicht", headers={"Authorization": f"Bearer {schluessel}"})
    assert ohne.status_code == 400 and "X-Vermoegen-Benutzer" in ohne.get_json()["fehler"]
    # status braucht keinen Benutzer (Prüfung der Verbindung im Config-Flow)
    assert client.get("/api/v1/status", headers={"Authorization": f"Bearer {schluessel}"}).status_code == 200
    fremd = {"Authorization": f"Bearer {schluessel}", "X-Vermoegen-Benutzer": ANDERER}
    status, antwort = api("get", "uebersicht", headers=fremd)
    assert status == 200 and antwort["konten"] == [] and antwort["nettovermoegen"] == 0
    status, antwort = api("post", "umsatz", headers=fremd, json={"konto": "Girokonto", "betrag": "5"})
    assert status == 400 and "nicht gefunden" in antwort["fehler"]
    status, antwort = api("post", "umsatz", headers=fremd, json={"konto": "1", "betrag": "5"})
    assert status == 400
    status, antwort = api("get", "uebersicht")
    assert antwort["konten"][0]["name"] == "Girokonto"


def test_regelmaessig_ueber_api(api):
    status, antwort = api("post", "regelmaessig", json={"name": "Gehalt", "art": "einnahme", "betrag": 3000,
                                                        "erste": "2025-01-28", "kategorie": "gehalt"})
    assert status == 201 and antwort["posten"]["je_monat"] == 3000
    status, antwort = api("post", "regelmaessig", json={"name": "Hausrat", "betrag": "120", "rhythmus": 12,
                                                        "erste": "2025-03-01", "kategorie": "versicherung"})
    assert status == 201 and antwort["posten"]["je_monat"] == -10
    status, antwort = api("post", "regelmaessig", json={"name": "X", "betrag": "1", "kategorie": "quatsch"})
    assert status == 400 and "Kategorie" in antwort["fehler"]
    status, antwort = api("get", "regelmaessig")
    assert status == 200
    assert antwort["auswertung"]["einnahmen_je_monat"] == 3000
    assert antwort["auswertung"]["ausgaben_je_monat"] == 10
    assert len(antwort["prognose_konten"]) >= 12 and len(antwort["posten"]) == 2
    status, antwort = api("post", "regelmaessig/aendern", json={"posten": "Hausrat", "betrag": "150"})
    assert status == 200 and antwort["geaendert"] == ["betrag"] and antwort["posten"][0]["betrag"] == 150
    status, antwort = api("post", "regelmaessig/aendern", json={"posten": "Gehalt", "aktiv": False})
    assert status == 200 and antwort["posten"][0]["aktiv"] is False
    status, antwort = api("post", "regelmaessig/aendern", json={"posten": "Unbekannt", "betrag": "1"})
    assert status == 400


def test_darlehen_ereignisse_ueber_api(client, api):
    status, _ = api("post", "restschuld", json={"schuld": "Fehlt", "restschuld": 1})
    assert status in (400, 404)
    c = client
    c.post("/schulden/neu", data={"csrf": c.csrf, "name": "Bau", "beginn": "2025-01-01", "ursprungsbetrag": "100000",
                                  "zinssatz": "3", "rate": "1000", "aktiv": "1"})
    status, a = api("post", "restschuld", json={"schuld": "Bau", "art": "sondertilgung", "datum": "2025-06-15",
                                                "restschuld": 5000})
    assert status == 201 and a["art"] == "sondertilgung"
    status, a = api("post", "restschuld", json={"schuld": "Bau", "art": "quatsch", "restschuld": 1})
    assert status == 400
    status, a = api("post", "restschuld", json={"schuld": "Bau", "art": "zinssatz", "datum": "2026-01-01",
                                                "restschuld": 4.1})
    assert status == 201
    status, plan = api("get", "tilgungsplan?name=Bau&jahr=2025")
    assert any(b["text"].startswith("Sondertilgung") for b in plan["buchungen"])
    assert plan["voraussichtlich_getilgt"] > "2030"
