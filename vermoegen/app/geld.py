"""Zahlen und Datumsangaben lesen und im deutschen Format ausgeben."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

NULL = Decimal("0")
CENT = Decimal("0.01")

_TAUSENDER_PUNKT = re.compile(r"^\d{1,3}(\.\d{3})+$")
_TAUSENDER_KOMMA = re.compile(r"^\d{1,3}(,\d{3})+$")


class Eingabefehler(ValueError):
    """Eine Eingabe lässt sich nicht als Zahl oder Datum lesen."""


def zahl(wert, *, leer_ist_null=False) -> Decimal:
    """Liest Beträge wie '1.234,56', '-1234.56', '1,234.56 €' oder '12,50-'."""
    if isinstance(wert, Decimal):
        return wert
    if isinstance(wert, (int, float)):
        return Decimal(str(wert))
    text = (wert or "").strip().replace("\u2212", "-")
    for weg in ("€", "EUR", " ", " ", "'"):
        text = text.replace(weg, "")
    if not text:
        if leer_ist_null:
            return NULL
        raise Eingabefehler("Leerer Betrag")
    minus = False
    if text.endswith("-"):
        minus, text = True, text[:-1]
    if text.startswith("+"):
        text = text[1:]
    elif text.startswith("-"):
        minus, text = not minus, text[1:]
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", "") if _TAUSENDER_KOMMA.match(text) and text.count(",") > 1 else text.replace(",", ".")
    elif "." in text and _TAUSENDER_PUNKT.match(text) and text.count(".") > 1:
        text = text.replace(".", "")
    try:
        ergebnis = Decimal(text)
    except InvalidOperation:
        raise Eingabefehler(f"Kein gültiger Betrag: {wert!r}") from None
    if not ergebnis.is_finite():
        raise Eingabefehler(f"Kein gültiger Betrag: {wert!r}")
    return -ergebnis if minus else ergebnis


def datum(wert) -> str:
    """Liest '31.12.2025', '31.12.25', '2025-12-31' oder '31/12/2025' und gibt ISO zurück."""
    if isinstance(wert, (date, datetime)):
        return wert.strftime("%Y-%m-%d")
    text = (wert or "").strip()
    if not text:
        raise Eingabefehler("Leeres Datum")
    text = text.split(" ")[0].split("T")[0]
    for muster in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, muster).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise Eingabefehler(f"Kein gültiges Datum: {wert!r}")


def text_aus(d: Decimal) -> str:
    """Speicherform einer Zahl: ohne Exponent, ohne überflüssige Nullen."""
    d = zahl(d)
    s = format(d.normalize(), "f")
    return "0" if s in ("-0", "") else s


def euro(d, *, vorzeichen=False) -> str:
    d = zahl(d, leer_ist_null=True).quantize(CENT, rounding=ROUND_HALF_UP)
    s = f"{abs(d):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if d < 0:
        s = "−" + s
    elif vorzeichen and d > 0:
        s = "+" + s
    return s + " €"


def stueck(d) -> str:
    d = zahl(d, leer_ist_null=True)
    s = format(d.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP).normalize(), "f")
    ganz, _, rest = s.partition(".")
    ganz = f"{int(ganz):,}".replace(",", ".") if ganz.lstrip("-").isdigit() else ganz
    if s.startswith("-") and not ganz.startswith("-"):
        ganz = "-" + ganz
    return ganz + ("," + rest if rest else "")


def prozent(d, *, vorzeichen=True) -> str:
    if d is None:
        return "–"
    d = zahl(d).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = f"{abs(d):.2f}".replace(".", ",")
    return ("−" if d < 0 else "+" if d > 0 and vorzeichen else "") + s + " %"


def datum_de(iso: str) -> str:
    if not iso:
        return ""
    j, m, t = iso[:10].split("-")
    return f"{t}.{m}.{j}"


def eingabe_zahl(d) -> str:
    """Zahl für ein Eingabefeld, mit Dezimalkomma."""
    if d is None or d == "":
        return ""
    return text_aus(zahl(d)).replace(".", ",")
