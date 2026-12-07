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

**Schulden** (Baufinanzierung, Autokredit, Privatdarlehen) haben Ursprungsbetrag, Beginn, optional Sollzins und
monatliche Rate sowie datierte Restschuld-Einträge, etwa aus dem Jahreskontoauszug. Ausgangspunkt ist der letzte
Eintrag, sonst der Ursprungsbetrag. Sind Zins und Rate hinterlegt, rechnet das Add-on die Restschuld ab dort je
vollem Monat wie bei einem Annuitätendarlehen fort (Restschuld plus Monatszins minus Rate, nie unter null); die Seite
der Schuld sagt dann, ab welchem Stand gerechnet wird. Sondertilgungen, Zinsbindungsenden und abweichende
Zahltage kennt die Rechnung nicht, der nächste Eintrag vom Kontoauszug macht den Wert wieder genau. Ohne Rate bleibt
die Restschuld bis zum nächsten Eintrag stehen.

Die **Übersicht** zeigt das Nettovermögen (Konten + Depots + Sachwerte − Schulden). Inaktive Posten fehlen in den
heutigen Summen, zählen im Verlauf aber mit; wer ein Konto auflöst, gleicht es vorher auf 0 ab.

## Diagramme

Jede Seite hat ein Verlaufsdiagramm mit wählbarem Zeitraum (1, 2 oder 5 Jahre oder alles). Die Übersicht zeigt das
Nettovermögen zusammen mit den Summen von Konten, Depots, Sachwerten und Schulden, die Listen von Konten, Depots,
Sachwerten und Schulden je eine Linie pro Posten (bis zu sieben) und die Summe, die Einzelseiten den Saldo, Marktwert
und Einstand des Depots, den Wert des Sachwerts, die Restschuld und bei Wertpapieren den Kursverlauf aus den
abgerufenen Tageskursen. Werte stehen an jedem Monatsende und heute; mit der Maus auf einem Punkt erscheinen Datum
und Betrag. Die Diagramme entstehen auf dem Server als SVG und brauchen keine Verbindung ins Internet.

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

Kurse von ETFs, Aktien und Fonds ruft das Add-on regelmäßig selbst ab, in der Vorgabe alle 4 Stunden, nach einem
Neustart sofort, wenn der letzte Abruf länger her ist. Abgerufen werden alle Wertpapiere, die in einem Depot
vorkommen, auch verkaufte, damit der Verlauf stimmt. Ein neues Wertpapier bekommt seine Kurse gleich nach der ersten
Transaktion, beim ersten Abruf mit Tageskursen der letzten fünf Jahre, danach jeweils den letzten Monat (so werden
Lücken nach einer Pause geschlossen).

Quelle sind die öffentlichen Schnittstellen von Yahoo Finance. Sie sind inoffiziell und können ohne Ankündigung
ausfallen oder Anfragen sperren; Fehler stehen beim Wertpapier und in der Übersicht. Das Symbol sucht der Abruf über
die ISIN: Findet die Suche nur den Heimatmarkt (London, New York), sucht sie mit dem vollen Namen nach einem
Euro-Handelsplatz (bevorzugt Xetra, dann Frankfurt, Stuttgart und weitere) und übernimmt nur einen Treffer mit genau
gleichem Namen und echter Kurshistorie. Das gefundene Symbol steht beim Wertpapier und lässt sich dort ändern; findet
die Suche nichts, das Symbol von Hand eintragen, z. B. `EUNL.DE`. Kurse in anderen Währungen werden abgelehnt, weil
das Add-on nicht umrechnet. Von Hand eingetragene Kurse überschreibt der Abruf nie.

## Optionen

`kursabruf` schaltet den regelmäßigen Abruf ein oder aus (Vorgabe: ein). `kursabruf_stunden` ist der Abstand
zwischen zwei Abrufen in Stunden, 1 bis 24 (Vorgabe 4). Die Knöpfe „Kurse jetzt abrufen“ gehen in jedem Fall.
