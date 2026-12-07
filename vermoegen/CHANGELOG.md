# Änderungen

## 0.2.0

Verlaufsdiagramme auf allen Seiten mit Zeitraum 1, 2, 5 Jahre oder alles: Gesamtvermögen mit Kategorien, je Liste
eine Linie pro Posten mit Summe, je Konto, Depot (Marktwert und Einstand), Wertpapier (Kurs), Sachwert und Schuld.
Kursabruf jetzt regelmäßig und in der Vorgabe eingeschaltet (alle 4 Stunden, Option `kursabruf_stunden` ersetzt
`kursabruf_uhrzeit`), mit eigener Symbolsuche über die ISIN an Euro-Handelsplätzen, Kurshistorie von fünf Jahren beim
ersten Abruf und sofortigem Abruf für neue Wertpapiere. Restschuld wird mit Sollzins und Rate monatlich
fortgeschrieben. Datenbank-Migration auf Schema 2.

## 0.1.0

Erste Fassung: Konten mit Umsätzen und CSV-Import, Depots mit Transaktionen, Bestand nach Durchschnittskosten,
realisierten Gewinnen und Dividenden, Kurse von Hand oder per Abruf, Sachwerte mit Bewertungen, Schulden mit
Restschuld, Übersicht mit Nettovermögen und Verlauf über 24 Monate.
