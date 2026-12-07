import io
import json
from urllib.parse import parse_qs, urlparse

import pytest

from app import kurse

TAG = 86400
BASIS = 1767225600  # 01.01.2026 00:00 UTC


@pytest.fixture(autouse=True)
def ohne_pause(monkeypatch):
    monkeypatch.setattr(kurse, "MIN_ABSTAND_SEKUNDEN", 0)
    monkeypatch.setattr(kurse.time, "sleep", lambda s: None)


def chart(waehrung="EUR", tage=10, start=100.0):
    return {"chart": {"result": [{
        "meta": {"currency": waehrung, "regularMarketPrice": start + tage, "regularMarketTime": BASIS + tage * TAG + 3600,
                 "gmtoffset": 3600},
        "timestamp": [BASIS + i * TAG + 8 * 3600 for i in range(tage)],
        "indicators": {"quote": [{"close": [start + i if i != 3 else None for i in range(tage)]}]},
    }]}}


class Netz:
    """Antwortet je nach URL wie Yahoo; merkt sich die Aufrufe."""

    def __init__(self, suche=None, charts=None):
        self.suche, self.charts, self.aufrufe = suche or {}, charts or {}, []

    def __call__(self, anfrage, timeout):
        url = urlparse(anfrage.full_url)
        self.aufrufe.append(anfrage.full_url)
        if "/search" in url.path:
            daten = {"quotes": self.suche.get(parse_qs(url.query)["q"][0], [])}
        else:
            symbol = url.path.rsplit("/", 1)[1]
            if symbol not in self.charts:
                raise OSError("HTTP Error 404")
            daten = self.charts[symbol]

        class Antwort(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return Antwort(json.dumps(daten).encode())


def test_verlauf_liest_schlusskurse():
    meta, k = kurse.verlauf("EUNL.DE", "1mo", Netz(charts={"EUNL.DE": chart()}))
    assert k[0] == ("2026-01-01", 100) and len(k) == 10  # Tag 3 ohne Kurs, dafür heute aus meta
    assert k[-1] == ("2026-01-11", 110)


def test_verlauf_nur_eur():
    with pytest.raises(ValueError, match="USD"):
        kurse.verlauf("AAPL", "1mo", Netz(charts={"AAPL": chart("USD")}))


def test_symbol_ueber_namen_gefunden():
    name = "iShares Core MSCI World UCITS ETF USD (Acc)"
    netz = Netz(
        suche={"IE00B4L5Y983": [{"symbol": "IWDA.L", "exchange": "LSE", "longname": name}],
               name: [{"symbol": "IWDA.AS", "exchange": "AMS", "longname": name},
                      {"symbol": "EUNL.DE", "exchange": "GER", "longname": name},
                      {"symbol": "XXX.DE", "exchange": "GER", "longname": "Anderer Fonds"}]},
        charts={"EUNL.DE": chart(), "IWDA.AS": chart()},
    )
    assert kurse.symbol_suchen("IE00B4L5Y983", netz) == ("EUNL.DE", name)


def test_symbol_ohne_historie_wird_uebersprungen():
    netz = Netz(
        suche={"IE00BK5BQT80": [{"symbol": "IE00BK5BQT80.SG", "exchange": "STU"},
                                {"symbol": "VWCE.DE", "exchange": "GER", "longname": "Vanguard"}],
               "Vanguard": []},
        charts={"IE00BK5BQT80.SG": chart(tage=1), "VWCE.DE": chart()},
    )
    assert kurse.symbol_suchen("IE00BK5BQT80", netz)[0] == "VWCE.DE"


def test_symbol_nicht_gefunden():
    with pytest.raises(ValueError, match="von Hand"):
        kurse.symbol_suchen("US0000000000", Netz())


def test_alle_abrufen(con):
    con.execute("INSERT INTO depot (id, name) VALUES (1, 'D')")
    con.execute("INSERT INTO wertpapier (id, name, isin) VALUES (1, 'World', 'IE00B4L5Y983')")
    con.execute("INSERT INTO wertpapier (id, name, isin, symbol) VALUES (2, 'Apple', 'US0378331005', 'AAPL')")
    con.execute("INSERT INTO wertpapier (id, name, isin) VALUES (3, 'Ohne Bestand', 'DE0000000001')")
    con.execute("INSERT INTO transaktion (depot_id, wertpapier_id, datum, art, stueck, kurs) VALUES (1, 1, '2025-01-01', 'kauf', '1', '1')")
    con.execute("INSERT INTO kurs VALUES (1, '2026-01-02', '99', 'manuell')")
    con.commit()
    netz = Netz(suche={"IE00B4L5Y983": [{"symbol": "EUNL.DE", "exchange": "GER", "longname": "W"}], "W": []},
                charts={"EUNL.DE": chart(), "AAPL": chart("USD")})
    assert kurse.alle_abrufen(con, netz) == (1, 1)
    assert con.execute("SELECT symbol FROM wertpapier WHERE id = 1").fetchone()[0] == "EUNL.DE"
    assert "range=5y" in [a for a in netz.aufrufe if "EUNL" in a][-1]
    assert con.execute("SELECT kurs, quelle FROM kurs WHERE datum = '2026-01-02'").fetchone()[:] == ("99", "manuell")
    assert con.execute("SELECT COUNT(*) FROM kurs WHERE wertpapier_id = 1").fetchone()[0] == 10
    assert "USD" in con.execute("SELECT letzter_abruf_fehler FROM wertpapier WHERE id = 2").fetchone()[0]
    assert not any("DE0000000001" in a for a in netz.aufrufe)
    assert con.execute("SELECT wert FROM einstellung WHERE schluessel = 'letzter_kursabruf'").fetchone()
