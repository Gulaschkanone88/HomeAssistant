# Vermögen

Private Vermögensverwaltung als Home-Assistant-Add-on. Die Oberfläche erscheint als „Vermögen“ in der Seitenleiste
und ist nur über Home Assistant (Ingress) erreichbar; das Add-on öffnet keinen eigenen Port und nimmt nur Anfragen vom
Supervisor an. Alle Daten liegen in einer SQLite-Datenbank unter `/data` und sind damit in jedem Home-Assistant-Backup
enthalten. Wer das Backup lesen kann, kann auch die Vermögensdaten lesen; Backups deshalb mit Passwort verschlüsseln.

## Was erfasst wird

**Konten** (Giro, Tagesgeld, Festgeld, Kreditkarte, Bargeld) führen einen Anfangssaldo zu einem Stichtag. Umsätze nach
diesem Tag werden aufaddiert, ältere werden angezeigt, zählen aber nicht. Weicht der Saldo vom Kontoauszug ab, trägt
„Saldo abgleichen“ die Differenz als Korrekturbuchung ein.

**Depots** bestehen aus Transaktionen (Kauf, Verkauf, Dividende/Ausschüttung, Einlieferung, Auslieferung). Der
Einstand wird nach der Durchschnittskostenmethode geführt: Kaufgebühren erhöhen den Einstand, ein Verkauf mindert ihn
anteilig, der realisierte Gewinn ist Verkaufserlös minus Gebühren, Steuern und anteiligem Einstand. Bewertet wird mit
dem letzten Kurs bis zum Stichtag, ohne eingetragenen Kurs mit dem letzten Transaktionskurs (die Übersicht weist
darauf hin). Das ist eine Übersicht, keine steuerliche Rechnung: Für die Abgeltungsteuer gilt FIFO, und
Vorabpauschalen oder Teilfreistellungen werden nicht berechnet. Das Verrechnungskonto eines Depots wird als normales
Konto angelegt.

**Sachwerte** (Immobilie, Fahrzeug, Edelmetall usw.) haben datierte Bewertungen; es gilt jeweils die letzte bis zum
Stichtag. Damit der Verlauf stimmt, die erste Bewertung auf das Kaufdatum legen.

**Schulden** (Baufinanzierung, Autokredit, Privatdarlehen) haben Ursprungsbetrag, Beginn, optional Zins und Rate sowie
datierte Restschuld-Einträge, etwa aus dem Jahreskontoauszug. Ohne Eintrag gilt der Ursprungsbetrag. Zwischen zwei
Einträgen bleibt die Restschuld stehen; sie wird nicht aus Rate und Zins hochgerechnet. Die angezeigten Monatszinsen
sind eine Näherung (Restschuld × Zins ÷ 12).

Die **Übersicht** zeigt das Nettovermögen (Konten + Depots + Sachwerte − Schulden) und den Verlauf an den letzten 24
Monatsenden. Inaktive Posten fehlen in den heutigen Summen, zählen im Verlauf aber mit; wer ein Konto auflöst, gleicht
es vorher auf 0 ab.

## CSV-Import

Konten und Depots nehmen CSV-Exporte der Banken und Broker an. Kodierung (UTF-8 oder Windows-1252), Trennzeichen und
die Kopfzeile (auch nach Vorspann-Zeilen) werden erkannt, die Spalten ordnet man im zweiten Schritt zu; ein
Vorschlag aus den Spaltennamen ist vorausgefüllt. „Prüfen“ zeigt, was übernommen würde und welche Zeilen nicht lesbar
sind, erst „Importieren“ schreibt. Die Zuordnung wird je Konto bzw. Depot gespeichert. Jede Zeile bekommt einen
Fingerabdruck; ein zweiter Import derselben oder einer überlappenden Datei legt nichts doppelt an. Hat eine Bank das
Exportformat geändert, so dass sich Text oder Betrag einer Zeile unterscheiden, erkennt der Fingerabdruck das nicht.

Bei Depots wird die Art an Wörtern wie Kauf, Sparplan, Verkauf, Dividende, Ausschüttung, Einlieferung erkannt. Als
Betrag den Kurswert ohne Gebühren zuordnen, nicht den Endbetrag. Unbekannte ISINs werden als Wertpapier angelegt.

## Kurse

Kurse lassen sich je Wertpapier von Hand eintragen. Optional ruft das Add-on Kurse über die öffentliche
Chart-Schnittstelle von Yahoo Finance ab, dafür beim Wertpapier ein Symbol eintragen, das in EUR notiert, z. B.
`EUNL.DE` für Xetra. Diese Schnittstelle ist inoffiziell und kann ohne Ankündigung ausfallen; Fehler stehen beim
Wertpapier und in der Übersicht. Kurse in anderen Währungen werden abgelehnt, weil das Add-on nicht umrechnet. Von
Hand eingetragene Kurse überschreibt der Abruf nicht.

## Optionen

`kursabruf` schaltet den täglichen Abruf ein (Vorgabe: aus; der Knopf „Kurse jetzt abrufen“ geht immer).
`kursabruf_uhrzeit` legt die Uhrzeit in der Zeitzone von Home Assistant fest (Vorgabe 22:15, nach Handelsschluss
Xetra).
