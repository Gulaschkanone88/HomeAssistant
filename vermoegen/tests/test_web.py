import re

INGRESS = {"X-Ingress-Path": "/api/hassio_ingress/abc"}


def post(client, pfad, **daten):
    return client.post(pfad, data={"csrf": client.csrf, **daten}, headers=INGRESS)


def test_ohne_csrf_abgelehnt(client):
    assert client.post("/konten/neu", data={"name": "x"}).status_code == 400


def test_ip_sperre(app):
    app.config["ERLAUBTE_IP"] = "172.30.32.2"
    c = app.test_client()
    assert c.get("/", environ_base={"REMOTE_ADDR": "10.0.0.5"}).status_code == 403
    kopf = {"X-Remote-User-Id": "abc123"}
    assert c.get("/", headers=kopf, environ_base={"REMOTE_ADDR": "10.0.0.5"}).status_code == 403
    assert c.get("/", headers=kopf, environ_base={"REMOTE_ADDR": "172.30.32.2"}).status_code == 200
    # ohne Benutzer aus dem Supervisor keine Seite
    assert c.get("/", environ_base={"REMOTE_ADDR": "172.30.32.2"}).status_code == 403
    assert c.get("/", headers={"X-Remote-User-Id": "a b"}, environ_base={"REMOTE_ADDR": "172.30.32.2"}).status_code == 403


def test_leere_seiten(client):
    for pfad in ("/", "/konten", "/depots", "/wertpapiere", "/sachwerte", "/schulden", "/regelmaessig",
                 "/vertraege", "/freistellung", "/konten/neu", "/depots/neu", "/sachwerte/neu", "/schulden/neu",
                 "/vertraege/neu", "/freistellung/neu"):
        r = client.get(pfad, headers=INGRESS)
        assert r.status_code == 200, pfad
        assert b"&lt;p" not in r.data and b"&lt;svg" not in r.data, pfad  # kein maskiertes HTML
        assert b'<base href="/api/hassio_ingress/abc/">' in r.data


def test_ablauf(client):
    r = post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="31.12.2024", anfangssaldo="1.000,00", aktiv="1")
    assert r.status_code == 302 and r.headers["Location"] == "/api/hassio_ingress/abc/konten/1"
    post(client, "/konten/1/umsatz", datum="2025-01-05", betrag="-250,50", text="Miete")
    post(client, "/konten/1/saldo", datum="2025-01-31", saldo="800")
    seite = client.get("/konten/1?jahr=2025").get_data(as_text=True)
    assert "Saldenabgleich" in seite and "800,00 €" in seite

    post(client, "/depots/neu", name="Broker", aktiv="1")
    post(client, "/depots/1/transaktion", datum="2025-01-10", art="kauf", isin="IE00B4L5Y983",
         name="MSCI World", stueck="10", kurs="90", gebuehren="1")
    post(client, "/wertpapiere/1/kurs", datum="2025-02-01", kurs="100")
    seite = client.get("/depots/1").get_data(as_text=True)
    assert "1.000,00 €" in seite and "+99,00 €" in seite

    post(client, "/sachwerte/neu", name="Auto", kategorie="fahrzeug", aktiv="1")
    post(client, "/sachwerte/1/eintrag", datum="2025-01-01", betrag="15000")
    post(client, "/schulden/neu", name="Autokredit", glaeubiger="Bank", beginn="2025-01-01",
         ursprungsbetrag="12000", zinssatz="4,9", rate="250", aktiv="1")
    post(client, "/schulden/1/eintrag", datum="2025-02-01", betrag="11500")
    seite = client.get("/schulden/1").get_data(as_text=True)
    assert "11.500,00 €" in seite and "ab dem Stand vom 01.02.2025 berechnet" in seite

    from app import berechnung, db
    con = db.verbinden(client.application.config["DB_PFAD"])
    schuld = berechnung.schuld_stand(con, con.execute("SELECT * FROM schuld").fetchone(), berechnung.heute())
    from conftest import BENUTZER
    netto = berechnung.vermoegen(con, benutzer=BENUTZER).netto
    con.close()
    seite = client.get("/").get_data(as_text=True)
    assert netto == 800 + 1000 + 15000 - schuld and 0 < schuld < 11500
    from app.geld import euro
    assert euro(netto) in seite
    assert "<svg" in seite


def test_fehleingabe_bleibt_im_formular(client):
    r = post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="kein datum", anfangssaldo="5")
    assert r.status_code == 200 and "Stand am: Kein gültiges Datum" in r.get_data(as_text=True)


def test_csv_import(client):
    post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="2024-12-31", anfangssaldo="0", aktiv="1")
    csv = "Buchungstag;Verwendungszweck;Betrag\n02.01.2025;Strom;-85,00\n03.01.2025;Gehalt;3.000,00\n".encode()
    import io
    r = client.post("/konten/1/import", data={"csrf": client.csrf, "datei": (io.BytesIO(csv), "umsatz.csv")},
                    content_type="multipart/form-data")
    pfad = r.headers["Location"]
    token = re.search(r"import/([\w-]+)", pfad).group(1)
    seite = client.get(f"/import/{token}").get_data(as_text=True)
    assert "Spalten zuordnen" in seite
    daten = {"schritt": "pruefen", "kopfzeile": "1", "datum": "0", "text": "1", "betrag": "2"}
    seite = post(client, f"/import/{token}", **daten).get_data(as_text=True)
    assert "2 Einträge importieren" in seite
    r = post(client, f"/import/{token}", **{**daten, "schritt": "importieren"})
    assert r.status_code == 302
    assert "2.915,00 €" in client.get("/konten/1").get_data(as_text=True)
    # zweiter Import derselben Datei legt nichts doppelt an und nutzt die gespeicherte Vorlage
    r = client.post("/konten/1/import", data={"csrf": client.csrf, "datei": (io.BytesIO(csv), "umsatz.csv")},
                    content_type="multipart/form-data")
    token = re.search(r"import/([\w-]+)", r.headers["Location"]).group(1)
    r = post(client, f"/import/{token}", **{**daten, "schritt": "importieren"})
    seite = client.get("/konten/1").get_data(as_text=True)
    assert "0 Einträge übernommen, 2 schon vorhanden" in seite


def test_unbekannter_import(client):
    assert client.get("/import/../../etc").status_code == 404
    assert client.get("/import/" + "a" * 24).status_code == 302


def test_formulare_tragen_csrf(client):
    seite = client.get("/konten/neu").get_data(as_text=True)
    assert f'name="csrf" value="{client.csrf}"' in seite


def test_diagramme_und_zeitraum(client):
    post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="2024-01-31", anfangssaldo="100", aktiv="1")
    post(client, "/konten/neu", name="Tagesgeld", art="tagesgeld", anfangsdatum="2024-06-30", anfangssaldo="500", aktiv="1")
    post(client, "/schulden/neu", name="Kredit", beginn="2024-01-01", ursprungsbetrag="1000", aktiv="1")
    for pfad in ("/", "/konten", "/konten/1", "/schulden", "/schulden/1"):
        for z in ("12", "24", "60", "alle", "quatsch"):
            seite = client.get(f"{pfad}?zeitraum={z}", headers=INGRESS).get_data(as_text=True)
            assert "<svg" in seite, (pfad, z)
    seite = client.get("/konten?zeitraum=alle").get_data(as_text=True)
    assert "Summe" in seite and "Tagesgeld" in seite and 'class="legende"' in seite
    seite = client.get("/", headers=INGRESS).get_data(as_text=True)
    assert 'href="?zeitraum' not in seite and 'href="./?zeitraum=60"' in seite
    assert 'href="konten/1?zeitraum=12"' in client.get("/konten/1").get_data(as_text=True)


def test_regelmaessig_seite(client):
    post(client, "/konten/neu", name="Giro", art="giro", anfangsdatum="2024-12-31", anfangssaldo="500", aktiv="1")
    r = post(client, "/regelmaessig/neu", name="Gehalt", art="einnahme", betrag="2.500,00", rhythmus="1",
             erste="2025-01-28", kategorie="gehalt", konto_id="1", aktiv="1")
    assert r.status_code == 302
    post(client, "/regelmaessig/neu", name="Kfz-Steuer", art="ausgabe", betrag="240", rhythmus="12",
         erste="2025-05-01", kategorie="steuer", konto_id="", aktiv="1")
    r = post(client, "/regelmaessig/neu", name="Kaputt", art="ausgabe", betrag="1", rhythmus="5",
             erste="2025-05-01", kategorie="steuer", konto_id="", aktiv="1")
    assert r.status_code == 200 and "Rhythmus" in r.get_data(as_text=True)
    seite = client.get("/regelmaessig").get_data(as_text=True)
    assert "Gehalt" in seite and "Kfz-Steuer" in seite and "2.500,00 €" in seite and "20,00 €" in seite
    assert "<svg" in seite and "Giro" in seite
    bearbeiten = client.get("/regelmaessig/1/bearbeiten").get_data(as_text=True)
    assert '<option value="1" selected>' in bearbeiten  # Rhythmus und Konto vorausgewählt
    assert "Überschuss je Monat" in client.get("/").get_data(as_text=True)
