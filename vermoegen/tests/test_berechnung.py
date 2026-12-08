from decimal import Decimal

from app import berechnung as b


def konto(con, saldo="1000", am="2025-01-31"):
    cur = con.execute("INSERT INTO konto (name, anfangssaldo, anfangsdatum, benutzer) VALUES ('Giro', ?, ?, 'u')", (saldo, am))
    con.commit()
    return con.execute("SELECT * FROM konto WHERE id = ?", (cur.lastrowid,)).fetchone()


def test_saldo_zaehlt_erst_nach_anfangsdatum(con):
    k = konto(con)
    con.executemany("INSERT INTO umsatz (konto_id, datum, betrag) VALUES (?, ?, ?)",
                    [(k["id"], "2025-01-31", "-99"), (k["id"], "2025-02-01", "-100.50"), (k["id"], "2025-03-01", "2000")])
    assert b.konto_saldo(con, k, "2025-01-30") is None
    assert b.konto_saldo(con, k, "2025-01-31") == Decimal("1000")
    assert b.konto_saldo(con, k, "2025-02-15") == Decimal("899.50")
    assert b.konto_saldo(con, k, "2025-12-31") == Decimal("2899.50")


def depot_mit(con, transaktionen):
    con.execute("INSERT INTO depot (id, name) VALUES (1, 'Depot')")
    con.execute("INSERT INTO wertpapier (id, name, isin) VALUES (1, 'MSCI World', 'IE00B4L5Y983')")
    for t in transaktionen:
        con.execute("INSERT INTO transaktion (depot_id, wertpapier_id, datum, art, stueck, kurs, betrag, gebuehren, steuern)"
                    " VALUES (1, 1, ?, ?, ?, ?, ?, ?, ?)", t)
    con.commit()


def test_durchschnittskosten_und_realisierter_gewinn(con):
    depot_mit(con, [
        ("2025-01-10", "kauf", "10", "80", "800", "1", "0"),
        ("2025-02-10", "kauf", "10", "100", "1000", "1", "0"),
        ("2025-03-10", "verkauf", "5", "110", "550", "1", "2"),
        ("2025-04-10", "dividende", "0", "0", "20", "0", "5"),
    ])
    (p,) = b.depot_positionen(con, 1, "2025-12-31")
    # Einstand 1802 für 20 Stück, Abgang 5/20 = 450,50
    assert p.stueck == Decimal("15")
    assert p.einstand == Decimal("1351.50")
    assert p.realisiert == Decimal("550") - 1 - 2 - Decimal("450.50")
    assert p.dividenden == Decimal("15")
    # kein Kurs eingetragen: letzter Transaktionskurs
    assert p.kurs_aus_transaktion and p.kurs == Decimal("110")
    con.execute("INSERT INTO kurs (wertpapier_id, datum, kurs) VALUES (1, '2025-06-30', '120')")
    (p,) = b.depot_positionen(con, 1, "2025-12-31")
    assert p.marktwert == Decimal("1800") and p.kursdatum == "2025-06-30"
    (p,) = b.depot_positionen(con, 1, "2025-02-15")
    assert p.stueck == 20


def test_komplettverkauf_setzt_einstand_zurueck(con):
    depot_mit(con, [("2025-01-10", "kauf", "3", "10", "30", "0", "0"),
                    ("2025-01-11", "verkauf", "3", "12", "36", "0", "0")])
    (p,) = b.depot_positionen(con, 1, "2025-12-31")
    assert not p.offen and p.einstand == 0 and p.realisiert == 6
    assert b.depot_wert(con, 1, "2025-12-31") == 0


def test_vermoegen_und_verlauf(con):
    konto(con, "5000", "2024-12-31")
    con.execute("INSERT INTO sachwert (id, name, benutzer) VALUES (1, 'Auto', 'u')")
    con.execute("INSERT INTO bewertung (sachwert_id, datum, wert) VALUES (1, '2025-01-01', '12000')")
    con.execute("INSERT INTO schuld (id, name, ursprungsbetrag, beginn, benutzer) "
                "VALUES (1, 'Autokredit', '10000', '2025-01-01', 'u')")
    con.execute("INSERT INTO restschuld (schuld_id, datum, betrag) VALUES (1, '2025-06-30', '8000')")
    con.commit()
    v = b.vermoegen(con, "2025-03-31", benutzer="u")
    assert (v.summe_konten, v.summe_sachwerte, v.summe_schulden, v.netto) == (5000, 12000, 10000, 7000)
    assert b.vermoegen(con, "2025-07-01", benutzer="u").netto == 9000
    punkte = b.verlauf(con, 24, bis="2025-07-15", benutzer="u")
    assert punkte[0][0] == "2024-12-31" and punkte[-1] == ("2025-07-15", Decimal("9000"))
    assert len(punkte) == 8


def test_monatsenden():
    assert b.monatsenden("2025-03-10", 3) == ["2024-12-31", "2025-01-31", "2025-02-28"]


def test_stichtage():
    assert b.stichtage("2025-02-10", "2025-05-15", 24) == ["2025-02-10", "2025-02-28", "2025-03-31", "2025-04-30",
                                                          "2025-05-15"]
    assert b.stichtage("2020-01-01", "2025-05-15", 2) == ["2025-03-31", "2025-04-30", "2025-05-15"]
    assert b.stichtage("2025-05-01", "2025-05-15", None) == ["2025-05-01", "2025-05-15"]
    assert b.stichtage(None, "2025-05-15", 12) == []


def test_depot_verlauf_und_kursverlauf(con):
    depot_mit(con, [("2025-01-10", "kauf", "10", "100", "1000", "0", "0")])
    con.executemany("INSERT INTO kurs (wertpapier_id, datum, kurs) VALUES (1, ?, ?)",
                    [("2025-01-31", "110"), ("2025-02-28", "90")])
    v = b.depot_verlauf(con, 1, 12, bis="2025-03-15")
    assert v == [("2025-01-10", 1000, 1000), ("2025-01-31", 1100, 1000), ("2025-02-28", 900, 1000),
                 ("2025-03-15", 900, 1000)]
    assert [d for d, _ in b.kurs_verlauf(con, 1, 1, bis="2025-03-15")] == ["2025-02-28"]


def test_restschuld_wird_mit_rate_fortgeschrieben(con):
    con.execute("INSERT INTO schuld (id, name, ursprungsbetrag, zinssatz, rate, beginn) "
                "VALUES (1, 'Kredit', '12000', '6', '1060', '2025-01-15')")
    con.commit()
    s = con.execute("SELECT * FROM schuld").fetchone()
    assert b.schuld_stand(con, s, "2025-02-14") == 12000
    assert b.schuld_stand(con, s, "2025-02-15") == Decimal("11000.00")  # 12000 + 60 Zins - 1060
    assert b.schuld_stand(con, s, "2026-06-30") == 0  # nach 12 Raten getilgt, nie negativ
    # Saldoabgleich am 01.03.: Stand laut Bank, die bis dahin aufgelaufenen Zinsen bleiben
    con.execute("INSERT INTO restschuld (schuld_id, datum, betrag, art) VALUES (1, '2025-03-01', '10500', 'saldo')")
    assert b.schuld_stand(con, s, "2025-03-01") == 10500
    assert b.schuld_stand(con, s, "2025-03-14") == 10500
    # 16 Tage 6 % auf 11000 (29,33) + 14 Tage auf 10500 (24,50) = 53,83 Zinsen, 1006,17 Tilgung
    assert b.schuld_stand(con, s, "2025-03-15") == Decimal("9493.83")
    assert b.schuld_stand(con, s, "2025-03-15", mit_herkunft=True) == (Decimal("9493.83"), "2025-03-01")


def test_vermoegen_nur_eigene_posten(con):
    konto(con, "5000", "2024-12-31")
    con.execute("INSERT INTO konto (name, anfangssaldo, anfangsdatum, benutzer) VALUES ('Fremd', '700', '2024-12-31', 'x')")
    con.commit()
    assert b.vermoegen(con, "2025-03-31", benutzer="u").netto == 5000
    assert b.vermoegen(con, "2025-03-31", benutzer="x").netto == 700
    assert b.vermoegen(con, "2025-03-31", benutzer="niemand").netto == 0
    assert b.fruehestes_datum(con, "niemand") is None
