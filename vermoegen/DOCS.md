# Vermögen

Private Vermögensverwaltung als Home-Assistant-Add-on. Die Oberfläche erscheint als „Vermögen“ in der Seitenleiste
und ist nur über Home Assistant (Ingress) erreichbar; das Add-on öffnet keinen eigenen Port und nimmt nur Anfragen vom
Supervisor an. Alle Daten liegen in einer SQLite-Datenbank unter `/data` und sind damit in jedem Home-Assistant-Backup
enthalten. Wer das Backup lesen kann, kann auch die Vermögensdaten lesen; Backups deshalb mit Passwort verschlüsseln.

## Benutzer

Jeder Home-Assistant-Benutzer hat seine eigenen Daten und sieht nur diese, auch Administratoren. Das Add-on erkennt
den Benutzer an der Kennung, die der Supervisor bei jedem Aufruf über die Seitenleiste mitschickt; der Browser kann
sie nicht fälschen, weil der Supervisor solche Angaben aus der Anfrage entfernt und selbst setzt. Oben rechts steht,
als wer man angemeldet ist. Die Seitenleiste zeigt das Add-on allen Benutzern, nicht nur Administratoren.

Die Trennung schützt die Benutzer voreinander in der Oberfläche und über den Assistenten. Sie schützt nicht vor
Administratoren mit Zugriff auf Dateien oder Backups: Die Datenbank ist nicht verschlüsselt, und wer sie öffnet, sieht
alles.

Wertpapiere sind gemeinsame Stammdaten: Name, ISIN, Abrufsymbol und Kurse gibt es je ISIN einmal. Ein Benutzer sieht
ein Wertpapier, wenn er es angelegt hat oder es in einem seiner Depots liegt; welche Depots und Bestände ein anderer
hat, sieht er nicht. Ändert jemand das Symbol oder trägt einen Kurs von Hand ein, gilt das für alle, die dieses
Wertpapier halten.

Daten aus Version 0.2 gehören noch keinem Benutzer und sind deshalb zunächst unsichtbar. Ein Administrator sieht in
der Übersicht einen Hinweis und kann sie mit „Daten übernehmen“ seinem Benutzer zuordnen.

## Was erfasst wird

**Konten** (Giro, Tagesgeld, Festgeld, Kreditkarte, Bargeld) führen einen Anfangssaldo zu einem Stichtag. Umsätze nach
diesem Tag werden aufaddiert, ältere werden angezeigt, zählen aber nicht. Weicht der Saldo vom Kontoauszug ab, trägt
„Saldo abgleichen“ die Differenz als Korrekturbuchung ein.

**Depots** bestehen aus Transaktionen (Kauf, Verkauf, Dividende/Ausschüttung, Einlieferung, Auslieferung). Der
Einstand wird nach der Durchschnittskostenmethode geführt: Kaufgebühren erhöhen den Einstand, ein Verkauf mindert ihn
anteilig, der realisierte Gewinn ist Verkaufserlös minus Gebühren, Steuern und anteiligem Einstand. Bewertet wird mit
dem letzten Kurs bis zum Stichtag, ohne eingetragenen Kurs mit dem letzten Transaktionskurs (die Übersicht weist
darauf hin). „G/V gesamt“ ist unrealisierter plus realisierter Gewinn plus Dividenden. Das ist eine Übersicht, keine
steuerliche Rechnung: Für die Abgeltungsteuer gilt FIFO, und Vorabpauschalen oder Teilfreistellungen werden nicht
berechnet. Das Verrechnungskonto wird als normales Konto angelegt und im Depot ausgewählt; die Depotseite zeigt es
dann als Cash und den Wert mit Cash, im Vermögen zählt es nur einmal als Konto.

**Sachwerte** (Immobilie, Fahrzeug, Edelmetall, Beteiligung usw.) haben datierte Bewertungen; es gilt jeweils die
letzte bis zum Stichtag. Damit der Verlauf stimmt, die erste Bewertung auf das Kaufdatum legen. Dazu kommen Kaufdatum
und Kaufpreis, Nutzung, Adresse und die Angaben aus dem Grundbuch (Bestand, Abteilung II und III). Darlehen, die
den Sachwert finanzieren, und regelmäßige Posten, die zu ihm gehören (Miete, Hausgeld, Grundsteuer), werden beim
Darlehen bzw. Posten ausgewählt. Die Seite des Sachwerts zeigt dann Eigenkapital (Wert minus Restschulden),
Beleihung, Wertänderung seit Kauf, den Nettoertrag im Jahr (Einnahmen minus Kosten ohne Darlehensraten), die
Nettorendite auf Kaufpreis und Wert und den Cashflow nach Raten.

**Darlehen und Schulden** haben Darlehensbetrag, Beginn, Sollzins, monatliche Rate, den Tag der ersten vollen Rate,
die Zinsmethode, das Ende der Zinsbindung und optional Sicherheit und finanzierten Sachwert. Dazu kommen datierte
Ereignisse: Auszahlung (Teilauszahlungen in der Bauphase), Sondertilgung, neuer Zinssatz, neue Rate und
Saldoabgleich (Stand laut Bank, etwa aus dem Jahreskontoauszug). Ohne Auszahlung gilt der Darlehensbetrag am Beginn
als ausgezahlt.

Daraus rechnet das Add-on einen Tilgungsplan bis zum Ende: Zinsen laufen taggenau nach der Zinsmethode (Vorgabe
30/360, die deutsche kaufmännische Methode, sonst act/360 oder act/365) auf den jeweiligen Stand, jeder Abschnitt
mit gleichem Stand für sich auf Cent gerundet. Am Zahltag (Tag der ersten Rate) werden vor der ersten Rate nur die
Zinsen fällig (Bereitstellungsphase), danach die Rate, deren Rest tilgt. Ein Saldoabgleich setzt den Stand auf den
Wert der Bank; bis dahin aufgelaufene Zinsen bleiben stehen und gehen mit der nächsten Rate ab. Am selben Tag gilt:
erst Zinsen bis zu diesem Tag, dann neue Rate oder neuer Zinssatz, dann die Zahlung, dann Auszahlung, Sondertilgung
und Saldoabgleich. Nachgerechnet ist das an einem echten Baudarlehen mit dreizehn Teilauszahlungen: Zinsen, Raten und Stände
stimmen auf den Cent mit dem Tilgungsplan der bisherigen Software und den Salden der Bank überein. Die Seite des Darlehens zeigt Restschuld, Rate, voraussichtliches
Ende, Zinsen bisher und noch offen, Zinsen und Tilgung im laufenden Jahr, die Restschuld am Ende der Zinsbindung,
den Stand über die ganze Laufzeit, den Zins- und Tilgungsanteil der Rate und den Plan je Jahr mit den
Einzelbuchungen. Weicht die Bank ab (andere Rundung, Gebühren), macht der nächste Saldoabgleich den Wert wieder genau.

Die **Übersicht** zeigt das Nettovermögen (Konten + Depots + Sachwerte − Schulden) und eine Bilanz: Vermögen nach
Bankguthaben, Wertpapieren und Kategorien der Sachwerte, Verbindlichkeiten nach Art der Darlehen. Konten im Minus
(Dispo, Kreditkarte) stehen bei den Verbindlichkeiten. Dazu kommen ein gestapelter Balken Vermögen gegen
Verbindlichkeiten und die Vermögensgliederung als Ring. Inaktive Posten fehlen in den heutigen Summen, zählen im
Verlauf aber mit; wer ein Konto auflöst, gleicht es vorher auf 0 ab.

**Regelmäßige Einnahmen und Ausgaben** (Gehalt, Miete, Versicherungen, Abos, Sparpläne) sind Planung: Das Add-on
bucht sie nie, tatsächliche Zahlungen bleiben Kontoumsätze. Jeder Posten hat einen Betrag je Fälligkeit, einen
Rhythmus (monatlich, alle 2 Monate, vierteljährlich, halbjährlich, jährlich), eine erste und optional eine letzte
Fälligkeit, eine Kategorie und optional ein Konto und einen Sachwert. Fällig ist er jeweils am selben Tag des Monats
wie die erste Fälligkeit, in kürzeren Monaten am Monatsletzten. Als „variabel“ markierte Posten sind geschätzte
Pauschalen (Lebensmittel, Freizeit); die Monatsrechnung zeigt, was nach den festen Posten verbleibt und was nach den
Pauschalen.

Drei Arten von Posten entstehen automatisch und lassen sich nur an ihrer Quelle ändern: die aktuelle Rate jedes
aktiven Darlehens bis zu seinem voraussichtlichen Ende (abwählbar beim Darlehen, wenn die Rate schon als eigener
Posten erfasst ist), die Dividenden je Depot als Durchschnitt der letzten zwölf Monate (netto) und die Beiträge
laufender Verträge.

Die Seite „Regelmäßig“ zeigt Einnahmen, Ausgaben und Überschuss je Monat als Durchschnitt der nächsten zwölf Monate
(jährliche Posten zählen also mit einem Zwölftel, befristete nur bis zu ihrem Ende), die Sparquote (Posten der
Kategorie „Sparen / Sparplan“ plus Überschuss, geteilt durch die Einnahmen), einen Balken regelmäßig gegen variabel,
die Jahresübersicht je Monat, die Summen je Kategorie, die Fälligkeiten der nächsten 60 Tage und eine Prognose der
Konten für zwölf Monate: die Summe der aktiven Konten heute, fortgeschrieben nur mit diesen Posten. Ändert sich ein
Betrag zu einem Datum, etwa bei einer Gehaltserhöhung, den alten Posten mit einer letzten Fälligkeit beenden und
einen neuen anlegen; der Assistent macht das mit „ab“ selbst.

**Verträge** (Arbeit, Miete, Versicherung, Energie, Telefon und Rundfunk, Abos, Dienstleistung und Kauf, Sonstiges)
haben Vertragspartner, Nummer, Beginn, Ende, Kündigungsfrist, „gekündigt zum“ und optional einen Beitrag mit
Zahlweise, Versicherungssumme und Selbstbeteiligung. Laufende Beiträge erscheinen unter „Regelmäßig“, bis zum
Vertragsende oder zur Kündigung. „Erloschen“ nimmt einen Vertrag aus der aktiven Liste. Konten, Depots,
Beteiligungen und Darlehen stehen in der Vertragsliste zur Übersicht mit.

**Freistellungsaufträge** je Person und Bank mit Gültigkeit. Die Seite prüft die Summe je Person gegen den
Sparer-Pauschbetrag (seit 2023 1.000 € je Person, 2.000 € bei gemeinsamem Auftrag, § 20 Abs. 9 EStG) und zeigt, wie
viel im laufenden Jahr ausgeschöpft ist: Dividenden brutto und realisierte Kursgewinne der Depots, deren Bank zum
Auftrag passt. Zinsen, Verlustverrechnung und Teilfreistellung kennt das Add-on nicht; maßgeblich ist die
Steuerbescheinigung der Bank.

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

## Assistent und MCP

Das Add-on bringt eine Home-Assistant-Integration mit, die seine Daten als Werkzeuge für Assist und den MCP-Server
von Home Assistant bereitstellt. Beim Start kopiert es sie nach `/config/custom_components/vermoegen` und legt dort
Adresse und Schlüssel der internen Schnittstelle ab (`verbindung.json`, nur für Home Assistant lesbar). Eine Meldung
in Home Assistant sagt, wenn sie neu ist oder aktualisiert wurde. Einrichten:

1. Home Assistant neu starten.
2. Unter Einstellungen → Geräte & Dienste → Integration hinzufügen „Vermögen“ wählen.
3. In der Integration „Model Context Protocol Server“ (oder beim Sprachassistenten) unter „Steuerung von Home
   Assistant“ zusätzlich die API „Vermögen“ einschalten.

Die 20 Werkzeuge lesen Übersicht mit Bilanz, Konten mit Umsätzen, Depots, Wertpapiere, Sachwerte und Darlehen,
Tilgungspläne, Verläufe, die regelmäßigen Posten, Verträge und Freistellungsaufträge und tragen Umsätze,
Saldenabgleiche, Transaktionen, Kurse, Bewertungen, Darlehensereignisse (Saldoabgleich, Auszahlung, Sondertilgung,
neuer Zinssatz, neue Rate), regelmäßige Posten und Verträge ein und legen Darlehen und Freistellungsaufträge an. Bei regelmäßigen Posten lassen sich außerdem Betrag, Ende und Aktiv ändern. Alles andere
Ändern und jedes Löschen geht nur in der Oberfläche.

Jeder Aufruf gilt für den Home-Assistant-Benutzer, dem das Gespräch gehört: beim MCP-Server der Benutzer, dessen
Zugriffstoken der MCP-Client verwendet, bei Assist der angemeldete Benutzer der App. Wer mehrere Benutzer hat, gibt
jedem MCP-Client das Token des jeweiligen Benutzers. Sprachsatelliten ohne angemeldeten Benutzer bekommen eine
Fehlermeldung statt Daten.

## Optionen

`kursabruf` schaltet den regelmäßigen Abruf ein oder aus (Vorgabe: ein). `kursabruf_stunden` ist der Abstand
zwischen zwei Abrufen in Stunden, 1 bis 24 (Vorgabe 4). Die Knöpfe „Kurse jetzt abrufen“ gehen in jedem Fall.
