"""Liniendiagramm als SVG, serverseitig erzeugt (keine externen Skripte, funktioniert offline)."""

from decimal import Decimal
from markupsafe import Markup, escape

from .geld import datum_de, euro

BREITE, HOEHE = 800, 260
RAND_L, RAND_R, RAND_O, RAND_U = 92, 16, 14, 30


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
    return euro(Decimal(str(wert))).replace(",00 €", " €")


def linie(punkte: list[tuple[str, Decimal]]) -> Markup:
    if len(punkte) < 2:
        return Markup('<p class="leise">Für einen Verlauf braucht es Angaben aus mindestens zwei Monaten.</p>')
    werte = [float(w) for _, w in punkte]
    unten, oben = min(werte + [0.0]), max(werte + [0.0])
    schritt = _schritt(oben - unten)
    unten = (unten // schritt) * schritt
    oben = -((-oben) // schritt) * schritt
    if oben == unten:
        oben = unten + schritt
    innen_b, innen_h = BREITE - RAND_L - RAND_R, HOEHE - RAND_O - RAND_U

    def x(i):
        return RAND_L + innen_b * i / (len(punkte) - 1)

    def y(w):
        return RAND_O + innen_h * (1 - (w - unten) / (oben - unten))

    teile = [f'<svg viewBox="0 0 {BREITE} {HOEHE}" class="diagramm" role="img" '
             f'aria-label="Verlauf des Nettovermögens">']
    w = unten
    while w <= oben + schritt / 2:
        teile.append(f'<line x1="{RAND_L}" x2="{BREITE - RAND_R}" y1="{y(w):.1f}" y2="{y(w):.1f}" '
                     f'class="{"null" if w == 0 else "gitter"}"/>')
        teile.append(f'<text x="{RAND_L - 8}" y="{y(w) + 4:.1f}" text-anchor="end">{escape(_kurz(w))}</text>')
        w += schritt
    jede = max(1, len(punkte) // 8)
    for i, (d, _) in enumerate(punkte):
        if i % jede == 0 or i == len(punkte) - 1:
            teile.append(f'<text x="{x(i):.1f}" y="{HOEHE - 8}" text-anchor="middle">{d[5:7]}/{d[2:4]}</text>')
    pfad = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(werte))
    teile.append(f'<polygon class="flaeche" points="{x(0):.1f},{y(max(unten, 0)):.1f} {pfad} '
                 f'{x(len(werte) - 1):.1f},{y(max(unten, 0)):.1f}"/>')
    teile.append(f'<polyline class="linie" points="{pfad}"/>')
    for i, (d, v) in enumerate(punkte):
        teile.append(f'<circle cx="{x(i):.1f}" cy="{y(float(v)):.1f}" r="3"><title>'
                     f'{escape(datum_de(d))}: {escape(euro(v))}</title></circle>')
    teile.append("</svg>")
    return Markup("".join(teile))
