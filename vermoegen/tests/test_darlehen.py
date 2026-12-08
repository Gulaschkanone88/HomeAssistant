"""Tilgungsplan gegen echte Werte eines Annuitätendarlehens (Bauphase mit Teilauszahlungen, 2,38 %, 30/360).

Die Sollwerte stammen aus dem Tilgungsplan eines anderen Programms, das mit den Kontoauszügen der Bank
abgeglichen wurde: Zeilen 01.12.2019 bis 01.02.2020 und der Stand am 08.12.2026.
"""

from decimal import Decimal

from app import darlehen as d

SCHULD = {"id": 1, "beginn": "2019-01-09", "ursprungsbetrag": "340000", "zinssatz": "2.38", "rate": "1105.31",
          "erste_rate": "2019-12-01", "zinsmethode": "30/360", "zins_fest_bis": "2038-10-31"}
E = [("2019-01-10", "auszahlung", "85600"), ("2019-03-15", "auszahlung", "7475.91"),
     ("2019-05-03", "auszahlung", "17443.79"), ("2019-06-04", "auszahlung", "24919.70"),
     ("2019-07-05", "auszahlung", "37379.55"), ("2019-07-16", "auszahlung", "32395.61"),
     ("2019-07-17", "auszahlung", "2250.00"), ("2019-07-26", "auszahlung", "29903.64"),
     ("2019-07-30", "auszahlung", "24919.70"), ("2019-09-20", "auszahlung", "34887.58"),
     ("2019-11-14", "auszahlung", "9967.88"), ("2019-12-04", "auszahlung", "4983.64"),
     ("2020-02-05", "auszahlung", "27369.69"), ("2020-04-01", "rate", "1239.16"), ("2021-03-05", "rate", "1241.00"),
     ("2020-04-01", "saldo", "337387.40"), ("2020-12-31", "saldo", "332203.48"), ("2021-03-05", "saldo", "330453.63"),
     ("2021-06-29", "saldo", "328693.34"), ("2023-01-09", "saldo", "317298.55"), ("2025-01-11", "saldo", "302278.21")]
EREIGNISSE = [{"datum": a, "art": b, "betrag": c} for a, b, c in E]


def zeile(plan, datum, art="zahlung"):
    return next(z for z in plan if z.datum == datum and z.art == art)


def test_bauphase_nur_zinsen_taggenau():
    p = d.plan(SCHULD, EREIGNISSE)
    assert zeile(p, "2019-02-01", "zinsen").zins == Decimal("118.84")
    assert zeile(p, "2019-03-01", "zinsen").zins == Decimal("169.77")
    assert zeile(p, "2019-04-01", "zinsen").zins == Decimal("177.68")  # zwei Abschnitte vor/nach Auszahlung
    assert zeile(p, "2019-11-01", "zinsen").zins == Decimal("589.40")


def test_annuitaet_wie_bank():
    p = d.plan(SCHULD, EREIGNISSE)
    z = zeile(p, "2019-12-01")
    assert (z.zins, z.tilgung, z.zahlung, z.stand) == (Decimal("600.61"), Decimal("504.70"), Decimal("1105.31"),
                                                       Decimal("306638.66"))
    z = zeile(p, "2020-01-01")
    assert (z.zins, z.tilgung, z.stand) == (Decimal("617.07"), Decimal("488.24"), Decimal("311134.06"))
    assert zeile(p, "2020-02-01").stand == Decimal("310645.83")
    assert zeile(p, "2020-02-05", "auszahlung").stand == Decimal("338015.52")


def test_stand_heute_mit_zinsvortrag_beim_saldoabgleich():
    p = d.plan(SCHULD, EREIGNISSE)
    assert d.stand_am(p, "2026-12-08") == Decimal("287197.74")


def test_kennzahlen_und_ende():
    p = d.plan(SCHULD, EREIGNISSE)
    k = d.kennzahlen(SCHULD, p, "2026-12-08")
    assert k.stand == Decimal("287197.74") and k.rate == Decimal("1241.00") and k.zinssatz == Decimal("2.38")
    assert k.ausgezahlt == Decimal("339496.69")
    assert k.berechnet_ab == "2025-01-11"
    assert k.ende == "2052-11-01"  # anderes Programm: voraussichtlich 01.11.2052
    assert 0 < k.stand_zinsbindung < k.stand
    assert p[-1].stand == 0 and p[-1].text == "Schlussrate"
    jahre = d.jahresuebersicht(p)
    j2020 = next(j for j in jahre if j["jahr"] == "2020")
    assert j2020["auszahlung"] == Decimal("27369.69") and j2020["zins"] > 0


def test_ohne_ereignisse_ursprungsbetrag_ab_beginn():
    s = {"id": 2, "beginn": "2025-01-01", "ursprungsbetrag": "12000", "zinssatz": "6", "rate": "500",
         "erste_rate": "", "zinsmethode": "30/360"}
    p = d.plan(s, [])
    erste = zeile(p, "2025-02-01")
    assert erste.zins == Decimal("60.00") and erste.tilgung == Decimal("440.00") and erste.stand == Decimal("11560.00")
    assert d.stand_am(p, "2024-12-31") == 0


def test_privatdarlehen_ohne_zins():
    s = {"id": 3, "beginn": "2024-05-01", "ursprungsbetrag": "8000", "zinssatz": "", "rate": "", "erste_rate": "",
         "zinsmethode": "30/360"}
    p = d.plan(s, [{"datum": "2025-01-01", "art": "sondertilgung", "betrag": "1000"}])
    assert d.stand_am(p, "2024-12-31") == 8000 and d.stand_am(p, "2026-01-01") == 7000
    assert [z.art for z in p] == ["auszahlung", "sondertilgung"]


def test_zinsaenderung_und_sondertilgung():
    s = {"id": 4, "beginn": "2025-01-01", "ursprungsbetrag": "100000", "zinssatz": "3", "rate": "1000",
         "erste_rate": "2025-02-01", "zinsmethode": "30/360"}
    e = [{"datum": "2025-06-01", "art": "zinssatz", "betrag": "4"},
         {"datum": "2025-06-15", "art": "sondertilgung", "betrag": "10000"}]
    p = d.plan(s, e)
    assert zeile(p, "2025-02-01").zins == Decimal("250.00")
    juli = zeile(p, "2025-07-01")
    vorher = zeile(p, "2025-06-01").stand
    # 14 Tage 4 % auf den alten Stand, 16 Tage auf den Stand nach Sondertilgung
    assert juli.zins == (vorher * Decimal("0.04") * 14 / 360).quantize(Decimal("0.01")) + \
        ((vorher - 10000) * Decimal("0.04") * 16 / 360).quantize(Decimal("0.01"))
