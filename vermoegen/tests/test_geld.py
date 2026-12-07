from decimal import Decimal

import pytest

from app.geld import Eingabefehler, datum, euro, prozent, stueck, text_aus, zahl


@pytest.mark.parametrize("roh, erwartet", [
    ("1.234,56", "1234.56"), ("-1.234,56", "-1234.56"), ("1,234.56", "1234.56"), ("12,50-", "-12.50"),
    ("1234.5", "1234.5"), ("0,5", "0.5"), ("1.234.567", "1234567"), ("+3,00 €", "3.00"), ("−", None),
    ("1 000,00 EUR", "1000.00"), ("abc", None), ("", None),
])
def test_zahl(roh, erwartet):
    if erwartet is None:
        with pytest.raises(Eingabefehler):
            zahl(roh)
    else:
        assert zahl(roh) == Decimal(erwartet)


@pytest.mark.parametrize("roh, erwartet", [
    ("31.12.2025", "2025-12-31"), ("2025-12-31", "2025-12-31"), ("01.02.25", "2025-02-01"),
    ("31/12/2025", "2025-12-31"), ("2025-12-31T10:00:00", "2025-12-31"),
])
def test_datum(roh, erwartet):
    assert datum(roh) == erwartet


def test_datum_falsch():
    with pytest.raises(Eingabefehler):
        datum("31.02.2025")


def test_ausgabe():
    assert euro(Decimal("1234567.891")) == "1.234.567,89 €"
    assert euro(Decimal("-5")) == "−5,00 €"
    assert euro(Decimal("5"), vorzeichen=True) == "+5,00 €"
    assert stueck(Decimal("1234.500000")) == "1.234,5"
    assert stueck(Decimal("0.123456789")) == "0,123457"
    assert prozent(Decimal("-3.456")) == "−3,46 %"
    assert text_aus(Decimal("1E+3")) == "1000"
    assert text_aus(Decimal("-0.00")) == "0"
