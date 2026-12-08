"""Verträge mit Beitrag als automatische Ausgabe, Freistellungsaufträge mit Höchstbetrag."""

from decimal import Decimal

from app import regelmaessig

from test_bilanz import seite
from test_schnittstelle import api  # noqa: F401  (Fixture)
from test_web import post


def test_vertrag_beitrag_in_regelmaessig(client, con):
    post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="2024-01-01", anfangssaldo="0", aktiv="1")
    post(client, "/vertraege/neu", name="Haftpflichtversicherung privat", kategorie="versicherung", partner="HUK Coburg",
         beitrag="63,84", rhythmus="12", faellig="2025-01-01", konto_id="1")
    post(client, "/vertraege/neu", name="Hausratversicherung", kategorie="versicherung", partner="HUK Coburg",
         beitrag="200", rhythmus="12", faellig="2025-03-01")
    post(client, "/vertraege/neu", name="Berufsunfähigkeit", kategorie="versicherung", partner="Nürnberger",
         beitrag="766,08", rhythmus="12", faellig="2025-06-01")
    post(client, "/vertraege/neu", name="Arbeitsvertrag", kategorie="arbeit", partner="CCM", beginn="2017-10-01")
    post(client, "/vertraege/neu", name="Altvertrag", kategorie="abo", beitrag="10", rhythmus="1", erloschen="1")
    s = seite(client, "/vertraege")
    assert "Versicherungsverträge" in s and "Arbeitsverträge" in s and "Forderungen (Konten)" in s
    assert "1.029,92 €" in s and "85,83 €" in s  # Summe Versicherungen im Jahr und je Monat
    assert "Altvertrag" not in s and "Altvertrag" in seite(client, "/vertraege?alle=1")
    auto = [e for e in regelmaessig.automatische(con, client.environ_base["HTTP_X_REMOTE_USER_ID"])
            if e["quelle"].startswith("vertraege/")]
    assert {e["kategorie"] for e in auto} == {"versicherung"} and len(auto) == 3
    a = regelmaessig.auswerten(auto)
    assert a.ausgaben == Decimal("85.83")
    # gekündigt in der Vergangenheit: kein Beitrag mehr
    con.execute("UPDATE vertrag SET gekuendigt_zum = '2020-01-01' WHERE name = 'Hausratversicherung'")
    con.commit()
    assert len([e for e in regelmaessig.automatische(con, client.environ_base["HTTP_X_REMOTE_USER_ID"])
                if e["quelle"].startswith("vertraege/")]) == 2


def test_vertrag_anderer_benutzer(client, anderer):
    post(anderer, "/vertraege/neu", name="Geheim", kategorie="sonstiges")
    assert "Geheim" not in seite(client, "/vertraege")
    assert client.get("/vertraege/1").status_code == 404
    assert post(client, "/vertraege/1/loeschen").status_code == 404


def test_freistellung_hoechstbetrag_und_verbrauch(client):
    post(client, "/freistellung/neu", inhaber="Frank", institut="ING-DiBa", betrag="801", gueltig_ab="2015-01-01")
    s = seite(client, "/freistellung")
    assert "199,00 €" in s  # noch frei bis 1.000 €
    post(client, "/freistellung/neu", inhaber="Frank", institut="BIW Bank", betrag="300", gueltig_ab="2024-01-01")
    s = seite(client, "/freistellung")
    assert "übersteigen den Pauschbetrag um 101,00 €" in s
    post(client, "/depots/neu", name="Depot", institut="ING-DiBa", aktiv="1")
    from datetime import date
    jahr = date.today().year
    post(client, "/depots/1/transaktion", datum=f"{jahr}-01-02", art="kauf", isin="IE00B4L5Y983", name="W",
         stueck="10", kurs="100")
    post(client, "/depots/1/transaktion", datum=f"{jahr}-01-03", art="dividende", isin="IE00B4L5Y983", betrag="50")
    post(client, "/depots/1/transaktion", datum=f"{jahr}-01-04", art="verkauf", isin="IE00B4L5Y983", stueck="5",
         kurs="120")
    s = seite(client, "/freistellung")
    assert "150,00 €" in s  # 50 Dividende + 100 Kursgewinn bei der ING


def test_vertraege_ueber_api(api):
    status, a = api("post", "vertrag", json={"name": "Strom", "kategorie": "energie", "partner": "eins",
                                             "beitrag": "95", "rhythmus": 1, "faellig": "2025-01-15"})
    assert status == 201
    status, a = api("post", "vertrag", json={"name": "strom", "partner": "eins"})
    assert status == 400 and "trotzdem" in a["fehler"]
    status, a = api("post", "vertrag", json={"name": "X", "kategorie": "quatsch"})
    assert status == 400
    status, v = api("get", "vertraege")
    assert v["vertraege"][0]["jahresbeitrag"] == 1140 and v["sparer_pauschbetrag"]["einzeln"] == 1000
    status, r = api("get", "regelmaessig")
    assert any(p["automatisch"] and p["name"].startswith("Strom") for p in r["posten"])


def test_darlehen_und_freistellung_ueber_api_anlegen(api, anderer):
    from test_darlehen import E
    status, a = api("post", "darlehen", json={
        "name": "Baufinanzierung", "art": "immobilie", "glaeubiger": "Allianz", "vertragsnr": "976290909",
        "beginn": "2019-01-09", "betrag": 340000, "zinssatz": "2,38", "rate": "1105,31", "erste_rate": "2019-12-01",
        "zinsmethode": "30/360", "zins_fest_bis": "2038-10-31"})
    assert status == 201 and a["schuld"]["darlehensbetrag"] == 340000 and a["schuld"]["art"] == "immobilie"
    status, a = api("post", "darlehen", json={"name": "baufinanzierung", "beginn": "2020-01-01", "betrag": 1})
    assert status == 400 and "trotzdem" in a["fehler"]
    for daten in ({"name": "X", "beginn": "2020-01-01"}, {"name": "X", "beginn": "2020-01-01", "betrag": 1, "art": "q"},
                  {"name": "X", "betrag": 1}, {"name": "X", "beginn": "2020-01-01", "betrag": 1, "zinssatz": 238}):
        assert api("post", "darlehen", json=daten)[0] == 400, daten
    for tag, art, betrag in E:
        assert api("post", "restschuld", json={"schuld": "Baufinanzierung", "datum": tag, "art": art,
                                               "restschuld": betrag})[0] == 201
    status, plan = api("get", "tilgungsplan?name=Baufinanzierung")
    assert plan["voraussichtlich_getilgt"] == "2052-11-01"

    status, f = api("post", "freistellung", json={"inhaber": "Frank", "bank": "ING-DiBa", "betrag": 1000,
                                                  "gueltig_ab": "2015-01-01"})
    assert status == 201 and f["summe_heute_gueltig"] == 1000 and f["warnung"] is None
    status, f = api("post", "freistellung", json={"inhaber": "Frank", "bank": "ING-DiBa", "betrag": 100})
    assert status == 400 and "trotzdem" in f["fehler"]
    status, f = api("post", "freistellung", json={"inhaber": "Frank", "bank": "BIW", "betrag": 50})
    assert status == 201 and "übersteigt" in f["warnung"]
    status, v = api("get", "vertraege")
    assert len(v["freistellungsauftraege"]) == 2
    # der andere Benutzer sieht nichts davon
    assert "Baufinanzierung" not in anderer.get("/schulden").get_data(as_text=True)
