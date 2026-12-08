"""Liniendiagramme als SVG, serverseitig erzeugt (keine externen Skripte, funktioniert offline).

Die x-Achse ist eine echte Zeitachse: Punkte liegen nach Datum, nicht nach Reihenfolge.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from markupsafe import Markup, escape

from .geld import datum_de, euro

BREITE, HOEHE = 800, 260
RAND_L, RAND_R, RAND_O, RAND_U = 92, 16, 14, 30
MONATE = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")


@dataclass
class Reihe:
    name: str
    punkte: list  # [(iso-datum, Decimal | None)]
    klasse: str = "r1"
    flaeche: bool = False
    gestrichelt: bool = False


def _schritt(spanne: float) -> float:
    roh = spanne / 4 or 1
    groesse = 10 ** len(str(int(roh))) / 10
    for f in (1, 2, 2.5, 5, 10):
        if roh <= f * groesse:
            return f * groesse
    return 10 * groesse


def _kurz(wert: float) -> str:
    if abs(wert) >= 1_000_000:
        return f"{wert / 1_000_000:.1f} Mio. €".replace(".", ",")
    if abs(wert) >= 10_000:
        return f"{wert / 1000:.0f} Tsd. €"
    text = euro(Decimal(str(wert)))
    return text.replace(",00 €", " €") if abs(wert) >= 10 else text


def _tag(iso: str) -> int:
    return date.fromisoformat(iso).toordinal()


def _beschriftungen(start: int, ende: int) -> list[tuple[int, str]]:
    """Monats- oder Jahresmarken, höchstens etwa neun."""
    a, b = date.fromordinal(start), date.fromordinal(ende)
    monate = (b.year - a.year) * 12 + b.month - a.month
    for schritt in (1, 2, 3, 6, 12, 24, 60):
        if monate / schritt <= 9:
            break
    marken = []
    j, m = a.year, a.month
    while True:
        m += 1
        if m > 12:
            j, m = j + 1, 1
        d = date(j, m, 1)
        if d.toordinal() > ende:
            break
        if (j * 12 + m - 1) % schritt == 0:
            text = str(j) if schritt >= 12 else f"{MONATE[m - 1]} {str(j)[2:]}"
            marken.append((d.toordinal(), text))
    return marken


def linien(reihen: list[Reihe], *, null_zeigen: bool = True, hinweis: str = "",
           markierung: tuple[str, str] | None = None) -> Markup:
    """markierung: (iso-datum, text) zeichnet eine senkrechte Linie, etwa für „heute“."""
    reihen = [r for r in reihen if any(w is not None for _, w in r.punkte)]
    alle = [(d, float(w)) for r in reihen for d, w in r.punkte if w is not None]
    if len({d for d, _ in alle}) < 2:
        return Markup('<p class="leise">' + escape(hinweis or "Für ein Diagramm braucht es Werte an mindestens "
                                                    "zwei Tagen.") + "</p>")
    werte = [w for _, w in alle] + ([0.0] if null_zeigen else [])
    unten, oben = min(werte), max(werte)
    if oben == unten:
        unten, oben = unten - abs(unten) * 0.1 - 1, oben + abs(oben) * 0.1 + 1
    schritt = _schritt(oben - unten)
    unten = (unten // schritt) * schritt
    oben = -((-oben) // schritt) * schritt
    start, ende = min(_tag(d) for d, _ in alle), max(_tag(d) for d, _ in alle)
    innen_b, innen_h = BREITE - RAND_L - RAND_R, HOEHE - RAND_O - RAND_U

    def x(tag: int) -> float:
        return RAND_L + innen_b * (tag - start) / (ende - start)

    def y(w: float) -> float:
        return RAND_O + innen_h * (1 - (w - unten) / (oben - unten))

    teile = [f'<svg viewBox="0 0 {BREITE} {HOEHE}" class="diagramm" role="img" '
             f'aria-label="{escape(", ".join(r.name for r in reihen))}">']
    w = unten
    while w <= oben + schritt / 2:
        teile.append(f'<line x1="{RAND_L}" x2="{BREITE - RAND_R}" y1="{y(w):.1f}" y2="{y(w):.1f}" '
                     f'class="{"null" if w == 0 and null_zeigen else "gitter"}"/>')
        teile.append(f'<text x="{RAND_L - 8}" y="{y(w) + 4:.1f}" text-anchor="end">{escape(_kurz(w))}</text>')
        w += schritt
    for tag, text in _beschriftungen(start, ende):
        teile.append(f'<line x1="{x(tag):.1f}" x2="{x(tag):.1f}" y1="{RAND_O}" y2="{HOEHE - RAND_U}" class="gitter"/>')
        teile.append(f'<text x="{x(tag):.1f}" y="{HOEHE - 8}" text-anchor="middle">{escape(text)}</text>')
    if markierung and start <= _tag(markierung[0]) <= ende:
        mx = x(_tag(markierung[0]))
        teile.append(f'<line x1="{mx:.1f}" x2="{mx:.1f}" y1="{RAND_O}" y2="{HOEHE - RAND_U}" class="markierung"/>')
        teile.append(f'<text x="{mx + 4:.1f}" y="{RAND_O + 12}" class="markierung">{escape(markierung[1])}</text>')
    basis = y(min(max(unten, 0), oben))
    for r in reihen:
        pkt = [(_tag(d), float(v), d, v) for d, v in r.punkte if v is not None]
        pfad = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v, _, _ in pkt)
        if r.flaeche and len(pkt) > 1:
            teile.append(f'<polygon class="flaeche {r.klasse}" points="{x(pkt[0][0]):.1f},{basis:.1f} {pfad} '
                         f'{x(pkt[-1][0]):.1f},{basis:.1f}"/>')
        teile.append(f'<polyline class="linie {r.klasse}{" gestrichelt" if r.gestrichelt else ""}" points="{pfad}"/>')
        sichtbar = len(pkt) <= 60
        for t, v, d, roh in pkt:
            teile.append(f'<circle class="{r.klasse}{"" if sichtbar else " unsichtbar"}" cx="{x(t):.1f}" '
                         f'cy="{y(v):.1f}" r="{3 if sichtbar else 4}"><title>{escape(r.name)} '
                         f'{escape(datum_de(d))}: {escape(euro(roh))}</title></circle>')
    teile.append("</svg>")
    if len(reihen) > 1:
        teile.append('<div class="legende">' + "".join(
            f'<span><i class="{r.klasse}{" gestrichelt" if r.gestrichelt else ""}"></i>{escape(r.name)}</span>'
            for r in reihen) + "</div>")
    return Markup("".join(teile))


def linie(punkte: list[tuple[str, Decimal]], name: str = "Wert", **kwargs) -> Markup:
    return linien([Reihe(name, punkte, flaeche=True)], **kwargs)
