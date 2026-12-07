import io
import json

from app import kurse


def antwort(daten):
    class A(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    return lambda anfrage, timeout: A(json.dumps(daten).encode())


def test_kurs_eur(con):
    con.execute("INSERT INTO wertpapier (id, name, isin, symbol) VALUES (1, 'X', 'IE00B4L5Y983', 'EUNL.DE')")
    con.execute("INSERT INTO wertpapier (id, name, isin, symbol) VALUES (2, 'Y', 'US0378331005', 'AAPL')")
    con.commit()
    daten = {"chart": {"result": [{"meta": {"currency": "EUR", "regularMarketPrice": 101.25,
                                            "regularMarketTime": 1767225600}}]}}
    usd = {"chart": {"result": [{"meta": {"currency": "USD", "regularMarketPrice": 200, "regularMarketTime": 1767225600}}]}}

    def oeffnen(anfrage, timeout):
        return antwort(daten if "EUNL" in anfrage.full_url else usd)(anfrage, timeout)

    kurse.time.sleep = lambda s: None
    assert kurse.alle_abrufen(con, oeffnen) == (1, 1)
    assert con.execute("SELECT datum, kurs FROM kurs").fetchall()[0][:] == ("2026-01-01", "101.25")
    assert "USD" in con.execute("SELECT letzter_abruf_fehler FROM wertpapier WHERE id = 2").fetchone()[0]


def test_manueller_kurs_wird_nicht_ueberschrieben(con):
    con.execute("INSERT INTO wertpapier (id, name, isin, symbol) VALUES (1, 'X', 'IE00B4L5Y983', 'EUNL.DE')")
    con.execute("INSERT INTO kurs VALUES (1, '2026-01-01', '99', 'manuell')")
    con.commit()
    daten = {"chart": {"result": [{"meta": {"currency": "EUR", "regularMarketPrice": 101.25,
                                            "regularMarketTime": 1767225600}}]}}
    kurse.time.sleep = lambda s: None
    kurse.alle_abrufen(con, antwort(daten))
    assert con.execute("SELECT kurs FROM kurs").fetchone()[0] == "99"
