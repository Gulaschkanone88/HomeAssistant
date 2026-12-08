from app import csvimport

SPARKASSE = (
    '"Auftragskonto";"Buchungstag";"Valutadatum";"Buchungstext";"Verwendungszweck";"Beguenstigter/Zahlungspflichtiger";"Betrag";"Waehrung"\n'
    '"DE001";"02.01.25";"02.01.25";"LASTSCHRIFT";"Strom Januar";"Stadtwerke";"-85,00";"EUR"\n'
    '"DE001";"03.01.25";"03.01.25";"GUTSCHRIFT";"Gehalt";"Arbeitgeber";"3.210,55";"EUR"\n'
    '"DE001";"03.01.25";"03.01.25";"LASTSCHRIFT";"Kaffee";"Bäckerei";"-2,50";"EUR"\n'
    '"DE001";"03.01.25";"03.01.25";"LASTSCHRIFT";"Kaffee";"Bäckerei";"-2,50";"EUR"\n'
).encode("cp1252")

MIT_VORSPANN = (
    "Kontoauszug;;;\nKonto;DE99;;\n\n"
    "Buchungsdatum;Empfänger;Verwendungszweck;Soll;Haben\n"
    "05.01.2025;Miete GmbH;Miete;900,00;\n"
    "06.01.2025;Max;Rückzahlung;;50,00\n"
).encode("utf-8")


def test_sparkasse():
    datei = csvimport.lesen(SPARKASSE)
    assert datei.trennzeichen == ";" and datei.kodierung == "cp1252" and datei.kopfzeile == 0
    z = csvimport.vorschlag(datei.spalten, csvimport.FELDER_KONTO)
    assert datei.spalten[z["datum"]] == "Buchungstag"
    assert datei.spalten[z["betrag"]] == "Betrag"
    assert datei.spalten[z["text"]] == "Verwendungszweck"
    assert datei.spalten[z["text2"]] == "Buchungstext"
    erg = csvimport.umsaetze(datei, z)
    assert not erg.fehler
    assert [s["betrag"] for s in erg.saetze] == ["-85", "3210.55", "-2.5", "-2.5"]
    assert erg.saetze[1]["text"] == "GUTSCHRIFT – Gehalt"
    assert len({s["hash"] for s in erg.saetze}) == 4  # gleiche Kaffees bleiben zwei Umsätze
    assert [s["hash"] for s in csvimport.umsaetze(csvimport.lesen(SPARKASSE), z).saetze] == [s["hash"] for s in erg.saetze]


def test_vorspann_und_soll_haben():
    datei = csvimport.lesen(MIT_VORSPANN)
    assert datei.kopfzeile == 3
    z = csvimport.vorschlag(datei.spalten, csvimport.FELDER_KONTO)
    assert "betrag" not in z and "soll" in z and "haben" in z
    erg = csvimport.umsaetze(datei, z)
    assert [s["betrag"] for s in erg.saetze] == ["-900", "50"]


def test_fehlerhafte_zeile():
    datei = csvimport.lesen(b"Datum;Betrag;Text\n01.01.2025;10,00;a\nkaputt;5;b\n")
    erg = csvimport.umsaetze(datei, {"datum": 0, "betrag": 1, "text": 2})
    assert len(erg.saetze) == 1 and "Zeile 3" in erg.fehler[0]


def test_depot():
    roh = ("Datum,Transaktion,ISIN,Wertpapier,Stück,Kurs,Betrag,Gebühren,Steuern\n"
           "2025-01-15,Sparplan,IE00B4L5Y983,iShares Core MSCI World,1.5,90.00,135.00,0,0\n"
           "2025-03-15,Ausschüttung,IE00B4L5Y983,iShares Core MSCI World,,,4.20,0,1.10\n"
           "2025-04-15,Verkauf,IE00B4L5Y983,iShares Core MSCI World,0.5,,50.00,1,0\n"
           "2025-04-16,Umbuchung,IE00B4L5Y983,x,1,1,1,0,0\n").encode()
    datei = csvimport.lesen(roh)
    z = csvimport.vorschlag(datei.spalten, csvimport.FELDER_DEPOT)
    erg = csvimport.transaktionen(datei, z)
    assert [s["art"] for s in erg.saetze] == ["kauf", "dividende", "verkauf"]
    assert erg.saetze[2]["kurs"] == "100"
    assert len(erg.fehler) == 1 and "Umbuchung" in erg.fehler[0]
