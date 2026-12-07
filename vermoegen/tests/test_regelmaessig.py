from decimal import Decimal

import pytest

from app import regelmaessig as r
from app.geld import Eingabefehler


def eintrag(**w):
    basis = {"id": 1, "name": "x", "art": "ausgabe", "betrag": "100", "rhythmus": 1, "erste": "2025-01-31",
             "ende": "", "aktiv": 1, "kategorie": "sonstiges", "konto_id": None, "benutzer": "u"}
    basis.update(w)
    return basis


def test_faelligkeiten_monatsende_und_rhythmus():
    assert r.faelligkeiten(eintrag(), "2025-01-01", "2025-04-30") == [
        "2025-01-31", "2025-02-28", "2025-03-31", "2025-04-30"]
    assert r.faelligkeiten(eintrag(erste="2024-02-29", rhythmus=12), "2025-01-01", "2028-12-31") == [
        "2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"]
    assert r.faelligkeiten(eintrag(rhythmus=3, erste="2020-01-15"), "2025-03-01", "2025-12-31") == [
        "2025-04-15", "2025-07-15", "2025-10-15"]
    assert r.faelligkeiten(eintrag(ende="2025-02-28"), "2025-01-01", "2025-12-31") == ["2025-01-31", "2025-02-28"]
    assert r.faelligkeiten(eintrag(aktiv=0), "2025-01-01", "2025-12-31") == []


def test_auswertung_zwoelf_monate():
    liste = [
        eintrag(name="Gehalt", art="einnahme", betrag="3000", kategorie="gehalt", erste="2025-01-28"),
        eintrag(name="Miete", betrag="1000", kategorie="wohnen", erste="2025-01-01"),
        eintrag(name="Sparplan", betrag="300", kategorie="sparen", erste="2025-01-01"),
        eintrag(name="Kfz-Versicherung", betrag="600", rhythmus=12, kategorie="versicherung", erste="2025-03-01"),
        eintrag(name="Kredit", betrag="200", kategorie="kredit", erste="2025-01-15", ende="2025-06-15"),
    ]
    a = r.auswerten(liste, "2025-01-01")
    assert a.einnahmen == 3000
    # 1000 + 300 + 600/12 + 200*6/12
    assert a.ausgaben == Decimal("1450.00") and a.sparen == 300 and a.tilgung == 100
    assert a.ueberschuss == Decimal("1550.00")
    assert a.sparquote == (Decimal("300") + Decimal("1550")) / 3000 * 100
    kat = {(x[0], x[1]): x[2] for x in r.nach_kategorie(liste, "2025-01-01")}
    assert kat[("ausgabe", "versicherung")] == 50 and kat[("einnahme", "gehalt")] == 3000


def test_naechste_und_prognose(con):
    con.execute("INSERT INTO konto (name, anfangsdatum, anfangssaldo, benutzer) VALUES ('Giro', '2025-01-01', '1000', 'u')")
    con.commit()
    liste = [eintrag(name="Gehalt", art="einnahme", betrag="3000", erste="2025-01-28"),
             eintrag(name="Miete", betrag="1000", erste="2025-02-01")]
    naechste = r.naechste(liste, 10, "2025-01-25")
    assert [(t, e["name"]) for t, e in naechste] == [("2025-01-28", "Gehalt"), ("2025-02-01", "Miete")]
    punkte = r.prognose(con, liste, "u", 3, "2025-01-15")
    assert punkte[0] == ("2025-01-15", Decimal("1000"))
    assert punkte[1] == ("2025-01-31", Decimal("4000"))
    assert punkte[2] == ("2025-02-28", Decimal("6000"))
    assert punkte[-1][0] == "2025-04-30"


def test_pruefen():
    with pytest.raises(Eingabefehler):
        r.pruefen({"name": "", "betrag": "1"})
    with pytest.raises(Eingabefehler):
        r.pruefen({"name": "x", "betrag": "0"})
    with pytest.raises(Eingabefehler):
        r.pruefen({"name": "x", "betrag": "1", "rhythmus": 5})
    with pytest.raises(Eingabefehler):
        r.pruefen({"name": "x", "betrag": "1", "erste": "2025-02-01", "ende": "2025-01-01"})
    w = r.pruefen({"name": "Netflix", "betrag": "-12,99", "rhythmus": "1", "erste": "01.02.2025", "kategorie": "abo"})
    assert w["betrag"] == "12.99" and w["art"] == "ausgabe" and w["erste"] == "2025-02-01" and w["aktiv"] == 1


def test_aendern_ab_datum_teilt_den_eintrag(con):
    nr = r.anlegen(con, "u", {"name": "Gehalt", "art": "einnahme", "betrag": "3000", "erste": "2025-01-28"})
    e = con.execute("SELECT * FROM wiederkehrend WHERE id = ?", (nr,)).fetchone()
    ergebnis = r.aendern(con, e, betrag="3200", ab="2025-04-01")
    alt = con.execute("SELECT * FROM wiederkehrend WHERE id = ?", (nr,)).fetchone()
    neu = con.execute("SELECT * FROM wiederkehrend WHERE id = ?", (ergebnis["nachfolger_id"],)).fetchone()
    assert alt["ende"] == "2025-04-27" and alt["betrag"] == "3000"
    assert neu["erste"] == "2025-04-28" and neu["betrag"] == "3200" and neu["benutzer"] == "u"
    assert r.auswerten(r.eintraege(con, "u"), "2025-06-01").einnahmen == 3200
    # ohne "ab" einfach überschreiben
    r.aendern(con, neu, betrag="3300")
    assert con.execute("SELECT betrag FROM wiederkehrend WHERE id = ?", (neu["id"],)).fetchone()[0] == "3300"
    with pytest.raises(Eingabefehler):
        r.aendern(con, neu)
