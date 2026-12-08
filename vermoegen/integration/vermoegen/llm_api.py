"""Werkzeuge für die LLM-Schnittstelle von Home Assistant (Assist und MCP-Server)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.util.json import JsonObjectType

from .client import VermoegenClient, VermoegenFehler
from .const import LLM_API_ID

_DATUM = "Datum als JJJJ-MM-TT"
_BETRAG = vol.Any(int, float, str)


OHNE_BENUTZER = (
    "Kein Home-Assistant-Benutzer bekannt. Die Vermögensdaten gehören jeweils einem Benutzer; dieses Werkzeug "
    "geht nur aus einer Sitzung mit angemeldetem Benutzer (MCP-Server mit dessen Zugriffstoken, Assist in der App), "
    "nicht über Sprachsatelliten ohne Benutzer."
)


class _Werkzeug(llm.Tool):
    """Ruft die Schnittstelle des Add-ons im Namen des Benutzers auf, dem das Gespräch gehört."""

    pfad: str
    schreibend = False

    def __init__(self, client: VermoegenClient) -> None:
        self.client = client

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> JsonObjectType:
        benutzer = llm_context.context.user_id if llm_context.context else None
        if not benutzer:
            return {"fehler": OHNE_BENUTZER}
        try:
            args = self.parameters(tool_input.tool_args or {})
        except vol.Invalid as err:
            return {"fehler": f"Ungültige Angabe: {err}"}
        try:
            return await self.ausfuehren(args, benutzer)
        except VermoegenFehler as err:
            return {"fehler": str(err)}

    async def ausfuehren(self, args: dict[str, Any], benutzer: str) -> dict[str, Any]:
        if self.schreibend:
            return await self.client.schreiben(self.pfad, benutzer, args)
        return await self.client.lesen(self.pfad, benutzer, **args)


# ---------------------------------------------------------------- Lesen

class Uebersicht(_Werkzeug):
    pfad = "uebersicht"
    name = "vermoegen_uebersicht"
    description = (
        "Nettovermögen mit Summen und allen aktiven Posten: Konten mit Saldo, Depots mit Marktwert, Sachwerte mit "
        "Wert, Schulden mit Restschuld. Guter Startpunkt; liefert auch die Namen für die anderen Werkzeuge. "
        "Optional zu einem früheren Stichtag."
    )
    parameters = vol.Schema({vol.Optional("stichtag", description=_DATUM + "; leer = heute"): str})



class Konto(_Werkzeug):
    pfad = "konto"
    name = "vermoegen_konto"
    description = (
        "Ein Konto mit Saldo und Umsätzen im Zeitraum, neueste zuerst, mit Summen der Eingänge und Ausgänge. "
        "Mit 'suche' nach Text oder Empfänger filtern, z. B. um Ausgaben für Strom oder Versicherungen zu finden."
    )
    parameters = vol.Schema({
        vol.Optional("konto", description="Name oder Nummer des Kontos; nur nötig, wenn es mehrere gibt"): str,
        vol.Optional("von", description=_DATUM + "; leer = 1. Januar des Vorjahres"): str,
        vol.Optional("bis", description=_DATUM + "; leer = heute"): str,
        vol.Optional("suche", description="Teil von Verwendungszweck oder Empfänger"): str,
        vol.Optional("limit", description="Höchstens so viele Umsätze (Vorgabe 200)"): vol.All(int, vol.Range(1, 1000)),
    })



class Depot(_Werkzeug):
    pfad = "depot"
    name = "vermoegen_depot"
    description = (
        "Ein Depot mit Positionen (Stück, Einstand, Kurs und Kursdatum, Marktwert, Gewinn absolut und in Prozent, "
        "Anteil am Depot, Dividenden), Summen, verkauften Positionen und den letzten Transaktionen."
    )
    parameters = vol.Schema({
        vol.Optional("depot", description="Name oder Nummer des Depots; nur nötig, wenn es mehrere gibt"): str,
        vol.Optional("stichtag", description=_DATUM + "; leer = heute"): str,
        vol.Optional("limit", description="Anzahl letzter Transaktionen (Vorgabe 50)"): vol.All(int, vol.Range(0, 1000)),
    })



class Wertpapiere(_Werkzeug):
    pfad = "wertpapiere"
    name = "vermoegen_wertpapiere"
    description = "Alle Wertpapiere mit ISIN, Symbol für den Kursabruf, letztem Kurs und Kursdatum sowie Abruffehlern."
    parameters = vol.Schema({})



class Posten(_Werkzeug):
    pfad = "posten"
    name = "vermoegen_sachwerte_und_schulden"
    description = (
        "Sachwerte mit Bewertungen und Schulden mit Gläubiger, Zins, Rate, Restschuld und den Einträgen vom "
        "Kontoauszug. berechnet_ab zeigt, dass die Restschuld aus Rate und Zins fortgeschrieben ist."
    )
    parameters = vol.Schema({})



class Verlauf(_Werkzeug):
    pfad = "verlauf"
    name = "vermoegen_verlauf"
    description = (
        "Zeitreihe an Monatsenden und heute: gesamt (Nettovermögen und Summen je Kategorie), oder für ein Konto, "
        "ein Depot (Marktwert und Einstand), ein Wertpapier (Kurs), einen Sachwert oder eine Schuld."
    )
    parameters = vol.Schema({
        vol.Optional("bereich", description="Was ausgewertet wird"): vol.In(
            ["gesamt", "konto", "depot", "wertpapier", "sachwert", "schuld"]),
        vol.Optional("name", description="Name des Postens bzw. ISIN des Wertpapiers; bei 'gesamt' leer lassen"): str,
        vol.Optional("monate", description="Zeitraum in Monaten rückwärts, 0 = alles (Vorgabe 24)"): vol.All(
            int, vol.Range(0, 240)),
    })



# ---------------------------------------------------------------- Eintragen

_TROTZDEM = vol.Optional(
    "trotzdem", description="true, wenn ein gleicher Eintrag am selben Tag bewusst ein zweites Mal gewollt ist")


class UmsatzEintragen(_Werkzeug):
    pfad = "umsatz"
    schreibend = True
    name = "vermoegen_umsatz_eintragen"
    description = (
        "Trägt einen Kontoumsatz ein. Ausgaben negativ, Eingänge positiv. Ein gleicher Umsatz am selben Tag wird "
        "abgelehnt, außer mit trotzdem=true. Vorher Betrag, Datum und Konto mit dem Nutzer klären."
    )
    parameters = vol.Schema({
        vol.Optional("konto", description="Name oder Nummer des Kontos"): str,
        vol.Optional("datum", description=_DATUM + "; leer = heute"): str,
        vol.Required("betrag", description="Betrag in EUR, Ausgabe negativ"): _BETRAG,
        vol.Optional("text", description="Verwendungszweck"): str,
        vol.Optional("gegenpartei", description="Empfänger oder Auftraggeber"): str,
        _TROTZDEM: bool,
    })



class SaldoAbgleichen(_Werkzeug):
    pfad = "saldo"
    schreibend = True
    name = "vermoegen_saldo_abgleichen"
    description = (
        "Gleicht ein Konto an den tatsächlichen Kontostand an: die Differenz wird als Korrekturbuchung "
        "'Saldenabgleich' eingetragen. Für Konten, deren Umsätze nicht einzeln gepflegt werden."
    )
    parameters = vol.Schema({
        vol.Optional("konto", description="Name oder Nummer des Kontos"): str,
        vol.Optional("datum", description=_DATUM + " des Kontostands; leer = heute"): str,
        vol.Required("saldo", description="Kontostand laut Bank in EUR"): _BETRAG,
    })



class TransaktionEintragen(_Werkzeug):
    pfad = "transaktion"
    schreibend = True
    name = "vermoegen_transaktion_eintragen"
    description = (
        "Trägt eine Depot-Transaktion ein: Kauf (auch Sparplan), Verkauf, Dividende/Ausschüttung, Einlieferung, "
        "Auslieferung. Bei Kauf/Verkauf Stück und Kurs je Stück oder den Kurswert ohne Gebühren angeben; bei "
        "Dividende den Bruttobetrag und einbehaltene Steuern. Eine neue ISIN legt das Wertpapier an und holt "
        "die Kurse. Verkäufe über den Bestand werden abgelehnt."
    )
    parameters = vol.Schema({
        vol.Optional("depot", description="Name oder Nummer des Depots"): str,
        vol.Required("art"): vol.In(["kauf", "verkauf", "dividende", "einlieferung", "auslieferung"]),
        vol.Required("isin", description="ISIN, 12 Zeichen"): str,
        vol.Optional("name", description="Name des Wertpapiers, wenn es neu ist"): str,
        vol.Optional("datum", description=_DATUM + "; leer = heute"): str,
        vol.Optional("stueck", description="Stückzahl, Bruchstücke erlaubt"): _BETRAG,
        vol.Optional("kurs", description="Kurs je Stück in EUR"): _BETRAG,
        vol.Optional("betrag", description="Kurswert ohne Gebühren bzw. Ausschüttung brutto, EUR"): _BETRAG,
        vol.Optional("gebuehren", description="Gebühren in EUR"): _BETRAG,
        vol.Optional("steuern", description="Steuern in EUR"): _BETRAG,
        vol.Optional("notiz"): str,
        _TROTZDEM: bool,
    })



class KursEintragen(_Werkzeug):
    pfad = "kurs"
    schreibend = True
    name = "vermoegen_kurs_eintragen"
    description = (
        "Trägt einen Kurs in EUR von Hand ein, z. B. für ein Wertpapier ohne automatischen Abruf. Von Hand "
        "eingetragene Kurse überschreibt der Abruf nicht."
    )
    parameters = vol.Schema({
        vol.Required("isin"): str,
        vol.Optional("datum", description=_DATUM + "; leer = heute"): str,
        vol.Required("kurs", description="Kurs je Stück in EUR"): _BETRAG,
    })



class BewertungEintragen(_Werkzeug):
    pfad = "bewertung"
    schreibend = True
    name = "vermoegen_bewertung_eintragen"
    description = "Trägt den aktuellen Wert eines Sachwerts ein (Immobilie, Fahrzeug, Edelmetall usw.)."
    parameters = vol.Schema({
        vol.Required("sachwert", description="Name oder Nummer des Sachwerts"): str,
        vol.Optional("datum", description=_DATUM + "; leer = heute"): str,
        vol.Required("wert", description="Wert in EUR"): _BETRAG,
        vol.Optional("notiz", description="Grundlage, z. B. Gutachten, Bodenrichtwert"): str,
    })



class RestschuldEintragen(_Werkzeug):
    pfad = "restschuld"
    schreibend = True
    name = "vermoegen_restschuld_eintragen"
    description = (
        "Trägt ein Ereignis eines Darlehens ein. Vorgabe ist der Saldoabgleich: Restschuld laut Kontoauszug, ab "
        "der das Add-on taggenau mit Zins und Rate weiterrechnet. Weitere Arten: auszahlung (Teilauszahlung in der "
        "Bauphase), sondertilgung, zinssatz (neuer Sollzins in Prozent, etwa nach Ende der Zinsbindung) und rate "
        "(neue monatliche Rate)."
    )
    parameters = vol.Schema({
        vol.Required("schuld", description="Name oder Nummer der Schuld"): str,
        vol.Optional("art", description="Art des Ereignisses, Vorgabe saldo"): vol.In(
            ["saldo", "auszahlung", "sondertilgung", "zinssatz", "rate"]),
        vol.Optional("datum", description=_DATUM + "; leer = heute"): str,
        vol.Required("restschuld", description="Betrag in EUR (bei art=zinssatz der Satz in Prozent)"): _BETRAG,
        vol.Optional("notiz"): str,
    })


class DarlehenAnlegen(_Werkzeug):
    pfad = "darlehen"
    schreibend = True
    name = "vermoegen_darlehen_anlegen"
    description = (
        "Legt ein Darlehen oder eine Schuld an. Danach Teilauszahlungen, Saldoabgleiche, Zins- und Ratenänderungen "
        "mit vermoegen_restschuld_eintragen ergänzen. Alle Angaben vorher mit dem Nutzer klären."
    )
    parameters = vol.Schema({
        vol.Required("name", description="Bezeichnung, z. B. Baufinanzierung"): str,
        vol.Optional("art", description="Vorgabe sonstiges"): vol.In(
            ["immobilie", "ratenkredit", "privat", "dispo", "sonstiges"]),
        vol.Optional("glaeubiger"): str,
        vol.Optional("vertragsnr"): str,
        vol.Required("beginn", description=_DATUM + " des Vertrags bzw. der ersten Auszahlung"): str,
        vol.Required("betrag", description="Darlehensbetrag in EUR"): _BETRAG,
        vol.Optional("zinssatz", description="Sollzins in Prozent p. a."): _BETRAG,
        vol.Optional("rate", description="Monatliche Rate in EUR (Zins und Tilgung)"): _BETRAG,
        vol.Optional("erste_rate", description=_DATUM + " der ersten vollen Rate; leer = ein Monat nach Beginn"): str,
        vol.Optional("zinsmethode", description="Vorgabe 30/360"): vol.In(["30/360", "act/360", "act/365"]),
        vol.Optional("zins_fest_bis", description=_DATUM + " Ende der Zinsbindung"): str,
        vol.Optional("sachwert", description="Name des finanzierten Sachwerts"): str,
        vol.Optional("sicherheit", description="z. B. Grundschuld Abt. III Nr. 1"): str,
        vol.Optional("sicherheit_betrag"): _BETRAG,
        vol.Optional("in_regelmaessig", description="Rate unter Regelmäßig zählen (Vorgabe true)"): bool,
        vol.Optional("notiz"): str,
        _TROTZDEM: bool,
    })


class FreistellungAnlegen(_Werkzeug):
    pfad = "freistellung"
    schreibend = True
    name = "vermoegen_freistellung_anlegen"
    description = (
        "Legt einen Freistellungsauftrag an. Die Antwort sagt, ob die Summe der gültigen Aufträge der Person den "
        "Sparer-Pauschbetrag übersteigt."
    )
    parameters = vol.Schema({
        vol.Required("inhaber", description="Name des Auftraggebers"): str,
        vol.Required("bank"): str,
        vol.Required("betrag", description="Betrag in EUR"): _BETRAG,
        vol.Optional("gueltig_ab", description=_DATUM + "; leer = heute"): str,
        vol.Optional("gueltig_bis", description=_DATUM + "; leer = unbefristet"): str,
        vol.Optional("gemeinsam", description="true bei gemeinsamem Auftrag von Ehe- oder Lebenspartnern"): bool,
        vol.Optional("notiz"): str,
        _TROTZDEM: bool,
    })


class Tilgungsplan(_Werkzeug):
    pfad = "tilgungsplan"
    name = "vermoegen_tilgungsplan"
    description = (
        "Tilgungsplan eines Darlehens: Restschuld heute, aktuelle Rate und Zinssatz, voraussichtliches Ende, "
        "Zinsen bisher und noch offen, Restschuld am Ende der Zinsbindung, die Ereignisse und je Jahr Zinsen, "
        "Tilgung und Stand. Mit jahr kommen die einzelnen Buchungen dieses Jahres dazu."
    )
    parameters = vol.Schema({
        vol.Required("name", description="Name oder Nummer der Schuld"): str,
        vol.Optional("jahr", description="Jahr (JJJJ) für die Einzelbuchungen"): vol.All(int, vol.Range(1950, 2150)),
    })


# ---------------------------------------------------------------- Verträge

_VERTRAGSKATEGORIEN = ["arbeit", "miete", "versicherung", "energie", "kommunikation", "abo", "dienstleistung",
                       "sonstiges"]


class Vertraege(_Werkzeug):
    name = "vermoegen_vertraege"
    pfad = "vertraege"
    description = (
        "Verträge (Versicherungen, Arbeit, Miete, Energie, Abos …) mit Partner, Nummer, Laufzeit, Kündigung und "
        "Beitrag, dazu die Freistellungsaufträge mit dem Sparer-Pauschbetrag und den Kapitalerträgen dieses Jahres "
        "je Bank."
    )
    parameters = vol.Schema({})


class VertragAnlegen(_Werkzeug):
    name = "vermoegen_vertrag_anlegen"
    pfad = "vertrag"
    schreibend = True
    description = (
        "Legt einen Vertrag an. Ein Beitrag erscheint automatisch als regelmäßige Ausgabe; dafür keinen eigenen "
        "regelmäßigen Posten anlegen. Angaben vorher mit dem Nutzer klären."
    )
    parameters = vol.Schema({
        vol.Required("name", description="Bezeichnung, z. B. Hausratversicherung"): str,
        vol.Optional("kategorie"): vol.In(_VERTRAGSKATEGORIEN),
        vol.Optional("partner", description="Vertragspartner, z. B. Versicherer"): str,
        vol.Optional("vertragsnr"): str,
        vol.Optional("beginn", description=_DATUM): str,
        vol.Optional("ende", description=_DATUM + "; leer = unbefristet"): str,
        vol.Optional("kuendigungsfrist", description="Freitext, z. B. 3 Monate zum Ablauf"): str,
        vol.Optional("gekuendigt_zum", description=_DATUM): str,
        vol.Optional("beitrag", description="Beitrag je Fälligkeit in EUR"): _BETRAG,
        vol.Optional("rhythmus", description="Zahlweise in Monaten: 1, 2, 3, 6 oder 12 (Vorgabe 12)"): vol.In(
            [1, 2, 3, 6, 12]),
        vol.Optional("faellig", description=_DATUM + " einer Fälligkeit des Beitrags"): str,
        vol.Optional("versicherungssumme"): _BETRAG,
        vol.Optional("selbstbeteiligung"): _BETRAG,
        vol.Optional("konto", description="Konto, von dem abgebucht wird"): str,
        vol.Optional("notiz"): str,
        _TROTZDEM: bool,
    })


# ---------------------------------------------------------------- Regelmäßige Einnahmen und Ausgaben

_KATEGORIEN = ["gehalt", "rente", "miete_ein", "kindergeld", "wohnen", "energie", "versicherung", "mobilitaet",
               "kommunikation", "abo", "lebenshaltung", "gesundheit", "kinder", "steuer", "kredit", "sparen",
               "kapital", "sonstiges"]


class Regelmaessig(_Werkzeug):
    name = "vermoegen_regelmaessig"
    pfad = "regelmaessig"
    description = (
        "Regelmäßige Einnahmen und Ausgaben (Gehalt, Miete, Versicherungen, Abos, Sparpläne): alle Posten mit "
        "Rhythmus und nächster Fälligkeit, Einnahmen, Ausgaben und Überschuss je Monat, Sparquote, Summen je "
        "Kategorie, Fälligkeiten der nächsten 60 Tage und eine Prognose der Kontostände für 12 Monate. Geplante "
        "Werte, nichts davon ist gebucht."
    )
    parameters = vol.Schema({})


class RegelmaessigAnlegen(_Werkzeug):
    name = "vermoegen_regelmaessig_anlegen"
    pfad = "regelmaessig"
    schreibend = True
    description = (
        "Legt eine regelmäßige Einnahme oder Ausgabe an (nur Planung, bucht nichts). Betrag positiv angeben, "
        "die Art sagt, ob Einnahme oder Ausgabe. Sparpläne als Kategorie 'sparen', Kreditraten als 'kredit'. "
        "Vorher prüfen, ob es den Posten schon gibt (vermoegen_regelmaessig), und Betrag, Rhythmus und erste "
        "Fälligkeit mit dem Nutzer klären. Darlehensraten, Dividenden und Vertragsbeiträge entstehen automatisch "
        "und werden nicht angelegt. Geschätzte Pauschalen (Lebensmittel, Freizeit) mit variabel=true."
    )
    parameters = vol.Schema({
        vol.Required("name", description="Bezeichnung, z. B. Miete, Gehalt, Kfz-Versicherung"): str,
        vol.Required("art"): vol.In(["einnahme", "ausgabe"]),
        vol.Required("betrag", description="Betrag je Fälligkeit in EUR, positiv"): _BETRAG,
        vol.Optional("rhythmus", description="Abstand in Monaten: 1, 2, 3, 6 oder 12 (Vorgabe 1)"): vol.In(
            [1, 2, 3, 6, 12]),
        vol.Optional("erste", description=_DATUM + " der ersten Fälligkeit; leer = heute"): str,
        vol.Optional("ende", description=_DATUM + " der letzten Fälligkeit; leer = unbefristet"): str,
        vol.Optional("kategorie"): vol.In(_KATEGORIEN),
        vol.Optional("konto", description="Name des Kontos, über das es läuft"): str,
        vol.Optional("sachwert", description="Name des Sachwerts, zu dem es gehört (z. B. vermietete Wohnung)"): str,
        vol.Optional("variabel", description="true bei geschätzter Pauschale"): bool,
        vol.Optional("notiz"): str,
    })


class RegelmaessigAendern(_Werkzeug):
    name = "vermoegen_regelmaessig_aendern"
    pfad = "regelmaessig/aendern"
    schreibend = True
    description = (
        "Ändert einen regelmäßigen Posten: neuer Betrag (mit 'ab' ab einem Datum, dann bleibt der alte Betrag für "
        "die Zeit davor erhalten), Ende setzen (z. B. gekündigter Vertrag) oder aktiv/inaktiv. Löschen und andere "
        "Änderungen nur in der Weboberfläche."
    )
    parameters = vol.Schema({
        vol.Required("posten", description="Name oder Nummer des Postens"): str,
        vol.Optional("betrag", description="Neuer Betrag je Fälligkeit in EUR, positiv"): _BETRAG,
        vol.Optional("ab", description=_DATUM + ", ab dem der neue Betrag gilt; leer = auch rückwirkend"): str,
        vol.Optional("ende", description=_DATUM + " der letzten Fälligkeit; leerer Text hebt das Ende auf"): str,
        vol.Optional("aktiv"): bool,
    })


API_PROMPT = (
    "Vermögen ist die private Vermögensverwaltung des angemeldeten Home-Assistant-Benutzers: Konten, Depots, "
    "Sachwerte, Darlehen mit Tilgungsplan, Verträge, Freistellungsaufträge und geplante regelmäßige Einnahmen und "
    "Ausgaben. Jeder Benutzer sieht nur seine "
    "eigenen Daten. Alle Beträge in EUR, Datumsangaben als JJJJ-MM-TT. Schulden werden positiv geführt und vom "
    "Nettovermögen abgezogen. Depotgewinne sind nach Durchschnittskosten gerechnet, keine steuerliche Rechnung. "
    "Regelmäßige Posten sind Planung und werden nie gebucht; tatsächliche Zahlungen sind Kontoumsätze. "
    "Darlehensraten, Dividenden und Vertragsbeiträge erscheinen dort automatisch. Beginne "
    "mit vermoegen_uebersicht. Vor jedem Eintragen Betrag, Datum und Posten mit dem Nutzer abgleichen und nichts "
    "aus Vermutungen eintragen; Löschen geht nur in der Weboberfläche des Add-ons. Die Daten sind privat: nicht "
    "ungefragt vorlesen oder weitergeben."
)


class VermoegenLLMAPI(llm.API):
    def __init__(self, hass: HomeAssistant, client: VermoegenClient) -> None:
        super().__init__(hass=hass, id=LLM_API_ID, name="Vermögen")
        self.client = client

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        c = self.client
        return llm.APIInstance(
            api=self,
            api_prompt=API_PROMPT,
            llm_context=llm_context,
            tools=[
                Uebersicht(c), Konto(c), Depot(c), Wertpapiere(c), Posten(c), Verlauf(c),
                UmsatzEintragen(c), SaldoAbgleichen(c), TransaktionEintragen(c), KursEintragen(c),
                BewertungEintragen(c), DarlehenAnlegen(c), RestschuldEintragen(c), Tilgungsplan(c),
                Regelmaessig(c), RegelmaessigAnlegen(c), RegelmaessigAendern(c), Vertraege(c), VertragAnlegen(c), FreistellungAnlegen(c),
            ],
        )
