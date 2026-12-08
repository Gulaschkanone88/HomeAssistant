"""Strikte Trennung: Jeder HA-Benutzer sieht und ändert nur seine eigenen Daten."""

from conftest import ANDERER, BENUTZER


def post(c, pfad, **daten):
    return c.post(pfad, data={"csrf": c.csrf, **daten})


def anlegen(c):
    post(c, "/konten/neu", name="Geheimkonto", art="giro", anfangsdatum="2025-01-31", anfangssaldo="4711", aktiv="1")
    post(c, "/konten/1/umsatz", datum="2025-02-01", betrag="-10", text="Kaffee")
    post(c, "/depots/neu", name="Geheimdepot", aktiv="1")
    post(c, "/depots/1/transaktion", art="kauf", datum="2025-02-01", isin="IE00B4L5Y983", name="Geheim-ETF",
         stueck="10", kurs="90")
    post(c, "/sachwerte/neu", name="Geheimauto", kategorie="fahrzeug", aktiv="1")
    post(c, "/sachwerte/1/eintrag", datum="2025-01-01", betrag="15000")
    post(c, "/schulden/neu", name="Geheimkredit", beginn="2025-01-01", ursprungsbetrag="5000", aktiv="1")
    post(c, "/schulden/1/eintrag", datum="2025-02-01", betrag="4000")
    post(c, "/regelmaessig/neu", name="Geheimgehalt", art="einnahme", betrag="3000", rhythmus="1",
         erste="2025-01-28", kategorie="gehalt", aktiv="1")


def test_anderer_benutzer_sieht_nichts(client, anderer):
    anlegen(client)
    assert "Geheimkonto" in client.get("/konten").get_data(as_text=True)
    for pfad in ("/", "/konten", "/depots", "/wertpapiere", "/sachwerte", "/schulden", "/regelmaessig"):
        seite = anderer.get(pfad).get_data(as_text=True)
        assert "Geheim" not in seite and "4.711" not in seite, pfad
    for pfad in ("/konten/1", "/depots/1", "/wertpapiere/1", "/sachwerte/1", "/schulden/1",
                 "/konten/1/bearbeiten", "/depots/1/bearbeiten", "/sachwerte/1/bearbeiten",
                 "/schulden/1/bearbeiten", "/regelmaessig/1/bearbeiten"):
        assert anderer.get(pfad).status_code == 404, pfad


def test_anderer_benutzer_aendert_nichts(client, anderer, con):
    anlegen(client)
    for pfad in ("/konten/1/umsatz", "/konten/1/saldo", "/konten/1/loeschen", "/umsatz/1/loeschen",
                 "/depots/1/transaktion", "/depots/1/loeschen", "/transaktion/1/loeschen",
                 "/wertpapiere/1/kurs", "/wertpapiere/1/kurs/2025-02-01/loeschen", "/wertpapiere/1/loeschen",
                 "/wertpapiere/1/abrufen", "/sachwerte/1/eintrag", "/sachwerte/1/loeschen", "/bewertung/1/loeschen",
                 "/schulden/1/eintrag", "/schulden/1/loeschen", "/restschuld/1/loeschen",
                 "/regelmaessig/1/loeschen", "/konten/1/bearbeiten", "/regelmaessig/1/bearbeiten"):
        r = post(anderer, pfad, datum="2025-03-01", betrag="1", saldo="0", kurs="1", art="kauf",
                 isin="IE00B4L5Y983", stueck="1", name="x", anfangsdatum="2025-01-01", erste="2025-01-01")
        assert r.status_code == 404, pfad
    assert con.execute("SELECT COUNT(*) FROM umsatz").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM transaktion").fetchone()[0] == 1
    assert con.execute("SELECT name FROM konto").fetchone()[0] == "Geheimkonto"
    assert con.execute("SELECT COUNT(*) FROM kurs WHERE quelle = 'manuell'").fetchone()[0] == 0


def test_beide_haben_eigene_daten(client, anderer, con):
    anlegen(client)
    post(anderer, "/konten/neu", name="Mein Konto", art="giro", anfangsdatum="2025-01-31", anfangssaldo="100",
         aktiv="1")
    zeile = con.execute("SELECT id, benutzer FROM konto WHERE name = 'Mein Konto'").fetchone()
    assert zeile["benutzer"] == ANDERER
    assert "Mein Konto" in anderer.get("/konten").get_data(as_text=True)
    assert "Mein Konto" not in client.get("/konten").get_data(as_text=True)
    # Anderes Depot mit demselben Wertpapier: Stammdaten gemeinsam, Bestand getrennt
    post(anderer, "/depots/neu", name="Depot B", aktiv="1")
    post(anderer, "/depots/2/transaktion", art="kauf", datum="2025-03-01", isin="IE00B4L5Y983", stueck="1", kurs="95")
    assert "Geheim-ETF" in anderer.get("/wertpapiere").get_data(as_text=True)
    assert "Geheimdepot" not in anderer.get("/depots").get_data(as_text=True)


def test_csv_import_eines_anderen(client, anderer):
    import io
    post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="2024-12-31", anfangssaldo="0", aktiv="1")
    csv = "Buchungstag;Betrag;Verwendungszweck\n02.01.2025;-12,50;Test\n".encode()
    r = client.post("/konten/1/import", data={"csrf": client.csrf, "datei": (io.BytesIO(csv), "k.csv")},
                    content_type="multipart/form-data")
    ziel = r.headers["Location"]
    assert client.get(ziel).status_code == 200
    assert anderer.get(ziel).status_code == 404


def test_altdaten_nur_admin_uebernimmt(client, anderer, con):
    con.execute("INSERT INTO konto (name, anfangsdatum, anfangssaldo, benutzer) VALUES ('Altes Konto', '2024-01-01', '50', '')")
    con.commit()
    assert "Altes Konto" not in client.get("/konten").get_data(as_text=True)
    assert "Daten übernehmen" in client.get("/").get_data(as_text=True)
    assert "Daten übernehmen" not in anderer.get("/").get_data(as_text=True)
    assert post(anderer, "/altdaten/uebernehmen").status_code == 403
    assert post(client, "/altdaten/uebernehmen").status_code == 302
    assert con.execute("SELECT benutzer FROM konto").fetchone()[0] == BENUTZER
    assert "Altes Konto" in client.get("/konten").get_data(as_text=True)
    assert "Daten übernehmen" not in client.get("/").get_data(as_text=True)


def test_name_in_der_kopfzeile(client):
    assert '<span class="wer"' in client.get("/").get_data(as_text=True)
