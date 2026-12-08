"""Bilanz, Immobilie mit Darlehen und Rendite, Depot mit Cash, automatische und variable Posten."""

from datetime import date, timedelta
from decimal import Decimal

from app import regelmaessig

from test_web import INGRESS, post

HEUTE = date.today()
VOR_JAHR = (HEUTE - timedelta(days=400)).isoformat()


def seite(client, pfad):
    r = client.get(pfad, headers=INGRESS)
    assert r.status_code == 200, pfad
    return r.get_data(as_text=True)


def anlegen(client):
    post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum=VOR_JAHR, anfangssaldo="-500", aktiv="1")
    post(client, "/konten/neu", name="Tagesgeld", art="tagesgeld", anfangsdatum=VOR_JAHR, anfangssaldo="10000", aktiv="1")
    post(client, "/sachwerte/neu", name="Wohnung", kategorie="immobilie", anschaffung_preis="200000",
         anschaffung_datum="2020-01-01", nutzung="vermietet", grundbuch="AG Chemnitz, Blatt 1", aktiv="1")
    post(client, "/sachwerte/1/eintrag", datum=VOR_JAHR, betrag="250000")
    post(client, "/schulden/neu", name="Baufi", kategorie="immobilie", beginn=VOR_JAHR, ursprungsbetrag="150000",
         zinssatz="3", rate="800", sachwert_id="1", in_regelmaessig="1", aktiv="1")
    post(client, "/regelmaessig/neu", name="Kaltmiete", art="einnahme", betrag="900", rhythmus="1", erste=VOR_JAHR,
         kategorie="miete_ein", sachwert_id="1", aktiv="1")
    post(client, "/regelmaessig/neu", name="Hausgeld", art="ausgabe", betrag="300", rhythmus="1", erste=VOR_JAHR,
         kategorie="wohnen", sachwert_id="1", aktiv="1")
    post(client, "/regelmaessig/neu", name="Lebensmittel", art="ausgabe", betrag="450", rhythmus="1", erste=VOR_JAHR,
         kategorie="lebenshaltung", variabel="1", aktiv="1")


def test_bilanz_konto_im_minus_ist_verbindlichkeit(client):
    anlegen(client)
    s = seite(client, "/")
    assert "Konten im Minus" in s and "Immobiliendarlehen" in s and "Immobilien" in s
    assert "Vermögensgliederung" in s and 'class="diagramm kreis"' in s and 'class="diagramm balken"' in s


def test_immobilie_eigenkapital_und_rendite(client, con):
    anlegen(client)
    s = seite(client, "/sachwerte/1")
    assert "Baufi" in s and "Kaltmiete" in s and "Darlehensrate Baufi" in s and "AG Chemnitz" in s
    # Nettoertrag 12 × (900 − 300) = 7.200 €, auf 200.000 € Kaufpreis 3,6 %
    assert "7.200,00 €" in s and "3,60 %" in s
    stand = con.execute("SELECT * FROM schuld").fetchone()
    from app import berechnung as b
    restschuld = b.schuld_stand(con, stand, HEUTE.isoformat())
    from app.geld import euro
    assert euro(Decimal(250000) - restschuld) in s


def test_automatische_und_variable_posten(client, con):
    anlegen(client)
    liste = regelmaessig.alle(con, client.environ_base["HTTP_X_REMOTE_USER_ID"])
    rate = [e for e in liste if isinstance(e, dict) and e["kategorie"] == "kredit"]
    assert len(rate) == 1 and Decimal(rate[0]["betrag"]) == 800 and rate[0]["quelle"] == "schulden/1"
    a = regelmaessig.auswerten(liste)
    assert a.aus_variabel == 450 and a.verbleibt_regelmaessig - a.aus_variabel == a.ueberschuss
    s = seite(client, "/regelmaessig")
    assert "automatisch" in s and "variabel" in s and "Es verbleiben nach Pauschalen" in s
    assert "Jahresübersicht" in s
    # abgewählt: keine automatische Rate mehr
    con.execute("UPDATE schuld SET in_regelmaessig = 0")
    con.commit()
    assert not [e for e in regelmaessig.alle(con, client.environ_base["HTTP_X_REMOTE_USER_ID"])
                if isinstance(e, dict) and e["kategorie"] == "kredit"]


def test_depot_cash_gv_und_dividenden(client, con):
    post(client, "/konten/neu", name="Verrechnung", art="giro", anfangsdatum=VOR_JAHR, anfangssaldo="1000", aktiv="1")
    post(client, "/depots/neu", name="Broker", depotnummer="123", konto_id="1", aktiv="1")
    post(client, "/depots/1/transaktion", datum=VOR_JAHR, art="kauf", isin="IE00B4L5Y983", name="World", stueck="10",
         kurs="100")
    gestern = (HEUTE - timedelta(days=30)).isoformat()
    post(client, "/depots/1/transaktion", datum=gestern, art="dividende", isin="IE00B4L5Y983", betrag="120")
    s = seite(client, "/depots/1")
    assert "G/V gesamt" in s and "Depot mit Cash" in s and "Investiert und Stand" in s and "Depot 123" in s
    assert "1.000,00 €" in s
    liste = regelmaessig.automatische(con, client.environ_base["HTTP_X_REMOTE_USER_ID"])
    div = [e for e in liste if e["kategorie"] == "kapital"]
    assert div and Decimal(div[0]["betrag"]) == Decimal("10.00") and div[0]["konto_name"] == "Verrechnung"


def test_fremder_sachwert_nicht_verknuepfbar(client, anderer, con):
    post(anderer, "/sachwerte/neu", name="Fremd", kategorie="immobilie", aktiv="1")
    r = post(client, "/schulden/neu", name="X", beginn="2024-01-01", ursprungsbetrag="1", sachwert_id="1", aktiv="1")
    assert "ungültige Auswahl" in r.get_data(as_text=True)
    r = post(client, "/regelmaessig/neu", name="X", art="ausgabe", betrag="1", rhythmus="1", erste="2024-01-01",
             kategorie="sonstiges", sachwert_id="1", aktiv="1")
    assert "ungültige Auswahl" in r.get_data(as_text=True)
    assert con.execute("SELECT COUNT(*) FROM schuld").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM wiederkehrend").fetchone()[0] == 0
