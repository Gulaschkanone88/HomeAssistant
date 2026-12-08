# Änderungen

Versionen nach dem Schema Jahr.Kalenderwoche.Laufnummer (ISO-Kalenderwoche, Laufnummer ab 0 je Woche), z. B.
2026.50.0 für die erste Fassung in KW 50/2026. Bis 0.2.0 wurde semantisch gezählt.

## 2026.50.3

Zwei neue Werkzeuge für Assist und MCP: `vermoegen_darlehen_anlegen` (Darlehen mit allen Stammdaten) und
`vermoegen_freistellung_anlegen` (mit Warnung, wenn der Sparer-Pauschbetrag überschritten wird). Damit lässt sich
ein Darlehen samt Ereignissen vollständig über den Assistenten erfassen.

## 2026.50.2

Behoben: Ohne genug Werte für ein Verlaufsdiagramm stand der Hinweis als HTML-Text (`<p class="leise">…`) auf der
Seite.

## 2026.50.1

Darlehen mit taggenauem Tilgungsplan: Ereignisse für Auszahlung, Sondertilgung, neuen Zinssatz, neue Rate und
Saldoabgleich, Zinsmethoden 30/360, act/360 und act/365, Bereitstellungsphase bis zur ersten Rate, Zinsbindung,
Sicherheit und finanzierter Sachwert. Neue Darlehensseite mit Kennzahlen, Stand über die Laufzeit, Zins- und
Tilgungsanteil und Plan je Jahr. Die Restschuld rechnet jetzt taggenau statt je vollem Monat; Werte zwischen zwei
Einträgen vom Kontoauszug können sich deshalb um einige Euro ändern. Übersicht mit gruppierter Bilanz (Konten im
Minus als Verbindlichkeit), Balken Vermögen/Verbindlichkeiten und Vermögensgliederung. Sachwerte mit Kaufdaten,
Nutzung, Adresse, Grundbuch, Eigenkapital und Nettorendite. Depots mit Depotnummer, Verrechnungskonto als Cash und
G/V gesamt. Regelmäßig mit variablen Pauschalen, automatischen Posten für Darlehensraten, Dividenden und
Vertragsbeiträge sowie Jahresübersicht je Monat. Neu: Verträge und Freistellungsaufträge. Drei neue Werkzeuge für
Assist und MCP (Tilgungsplan, Verträge lesen, Vertrag anlegen), das Restschuld-Werkzeug kennt jetzt alle
Ereignisarten. Datenbank-Migration auf Schema 4.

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
