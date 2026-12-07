# Änderungen

Versionen nach dem Schema Jahr.Kalenderwoche.Laufnummer (ISO-Kalenderwoche, Laufnummer ab 0 je Woche), z. B.
2026.50.0 für die erste Fassung in KW 50/2026. Bis 0.2.0 wurde semantisch gezählt.

## 2026.50.0

Getrennte Daten je Home-Assistant-Benutzer: Das Add-on liest den angemeldeten Benutzer aus dem Ingress und zeigt
jedem nur seine Konten, Depots, Sachwerte, Schulden und regelmäßigen Posten, auch Administratoren. Die Seitenleiste
zeigt das Add-on jetzt allen Benutzern. Daten aus 0.2 kann ein Administrator in der Übersicht übernehmen.
Neue Seite „Regelmäßig“ für geplante Einnahmen und Ausgaben mit Monatswerten, Sparquote, Kategorien, Fälligkeiten
und Kontoprognose über zwölf Monate. Neue Integration für Assist und den MCP-Server, die das Add-on selbst
installiert: 15 Werkzeuge zum Lesen und Eintragen, jeweils im Namen des Benutzers des Gesprächs. Datenbank-Migration
auf Schema 3.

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
