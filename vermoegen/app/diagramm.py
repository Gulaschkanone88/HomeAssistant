"""Liniendiagramme als SVG, serverseitig erzeugt (keine externen Skripte, funktioniert offline).

Die x-Achse ist eine echte Zeitachse: Punkte liegen nach Datum, nicht nach Reihenfolge.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from markupsafe import Markup, escape

from .geld import NULL, datum_de, euro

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


@dataclass
class Teil:
    name: str
    wert: Decimal
    klasse: str = "r1"
    link: str = ""


def balken(spalten: list[tuple[str, list[Teil]]], *, hoehe: int = 300, notiz: dict | None = None,
           breite_gesamt: int = 440) -> Markup:
    """Gestapelte Balken: je Spalte (Beschriftung, Teile von unten nach oben). Negative Teile werden ignoriert.

    notiz: {Spaltenindex: Text}, wird über dem Balken gezeigt (z. B. „Überschuss“).
    """
    spalten = [(t, [x for x in teile if x.wert > 0]) for t, teile in spalten]
    summen = [float(sum((x.wert for x in teile), NULL)) for _, teile in spalten]
    if not spalten or max(summen, default=0) <= 0:
        return Markup('<p class="leise">Noch keine Werte für ein Diagramm.</p>')
    oben = max(summen)
    schritt = _schritt(oben)
    oben = -((-oben) // schritt) * schritt
    innen_b, innen_h = breite_gesamt - RAND_L - RAND_R, hoehe - RAND_O - RAND_U - 10
    def y(w: float) -> float:
        return RAND_O + 10 + innen_h * (1 - w / oben)
    teile_svg = [f'<svg viewBox="0 0 {breite_gesamt} {hoehe}" class="diagramm balken" role="img" '
                 f'aria-label="{escape(", ".join(t for t, _ in spalten))}">']
    w = 0.0
    while w <= oben + schritt / 2:
        teile_svg.append(f'<line x1="{RAND_L}" x2="{breite_gesamt - RAND_R}" y1="{y(w):.1f}" y2="{y(w):.1f}" '
                         f'class="{"null" if w == 0 else "gitter"}"/>')
        teile_svg.append(f'<text x="{RAND_L - 8}" y="{y(w) + 4:.1f}" text-anchor="end">{escape(_kurz(w))}</text>')
        w += schritt
    feld = innen_b / len(spalten)
    breite = min(feld * 0.6, 160)
    gesehen: dict[str, str] = {}
    for i, (titel, teile) in enumerate(spalten):
        x0 = RAND_L + feld * i + (feld - breite) / 2
        basis = 0.0
        for t in teile:
            h = float(t.wert)
            y1, y0 = y(basis + h), y(basis)
            rechteck = (f'<rect class="{t.klasse}" x="{x0:.1f}" y="{y1:.1f}" width="{breite:.1f}" '
                        f'height="{max(y0 - y1, 0.5):.1f}"><title>{escape(t.name)}: {escape(euro(t.wert))}</title></rect>')
            teile_svg.append(f'<a href="{escape(t.link)}">{rechteck}</a>' if t.link else rechteck)
            if y0 - y1 >= 16:
                teile_svg.append(f'<text x="{x0 + breite / 2:.1f}" y="{(y0 + y1) / 2 + 4:.1f}" text-anchor="middle" '
                                 f'class="imbalken">{escape(_kurz(h))}</text>')
            basis += h
            gesehen.setdefault(t.name, t.klasse)
        teile_svg.append(f'<text x="{x0 + breite / 2:.1f}" y="{hoehe - 8}" text-anchor="middle">{escape(titel)}</text>')
        if notiz and i in notiz:
            teile_svg.append(f'<text x="{x0 + breite / 2:.1f}" y="{y(basis) - 6:.1f}" text-anchor="middle" '
                             f'class="notiz">{escape(notiz[i])}</text>')
    teile_svg.append("</svg>")
    teile_svg.append('<div class="legende">' + "".join(
        f'<span><i class="{k} block"></i>{escape(n)}</span>' for n, k in gesehen.items()) + "</div>")
    return Markup("".join(teile_svg))


def gruppenbalken(gruppen: list[tuple[str, list[Teil]]], *, hoehe: int = 260) -> Markup:
    """Nebeneinanderstehende Balken je Gruppe, z. B. je Monat Einnahmen und Ausgaben."""
    werte = [float(t.wert) for _, ts in gruppen for t in ts]
    if not werte or max(werte) <= 0:
        return Markup('<p class="leise">Noch keine Werte für ein Diagramm.</p>')
    oben = max(werte)
    schritt = _schritt(oben)
    oben = -((-oben) // schritt) * schritt
    innen_b, innen_h = BREITE - RAND_L - RAND_R, hoehe - RAND_O - RAND_U - 10
    def y(w: float) -> float:
        return RAND_O + 10 + innen_h * (1 - max(w, 0) / oben)
    s = [f'<svg viewBox="0 0 {BREITE} {hoehe}" class="diagramm balken" role="img">']
    w = 0.0
    while w <= oben + schritt / 2:
        s.append(f'<line x1="{RAND_L}" x2="{BREITE - RAND_R}" y1="{y(w):.1f}" y2="{y(w):.1f}" '
                 f'class="{"null" if w == 0 else "gitter"}"/>')
        s.append(f'<text x="{RAND_L - 8}" y="{y(w) + 4:.1f}" text-anchor="end">{escape(_kurz(w))}</text>')
        w += schritt
    feld = innen_b / len(gruppen)
    gesehen: dict[str, str] = {}
    for i, (titel, ts) in enumerate(gruppen):
        b = feld * 0.8 / max(len(ts), 1)
        for j, t in enumerate(ts):
            x0 = RAND_L + feld * i + feld * 0.1 + b * j
            s.append(f'<rect class="{t.klasse}" x="{x0:.1f}" y="{y(float(t.wert)):.1f}" width="{b * 0.92:.1f}" '
                     f'height="{max(y(0) - y(float(t.wert)), 0):.1f}"><title>{escape(titel)} {escape(t.name)}: '
                     f'{escape(euro(t.wert))}</title></rect>')
            gesehen.setdefault(t.name, t.klasse)
        s.append(f'<text x="{RAND_L + feld * (i + 0.5):.1f}" y="{hoehe - 8}" text-anchor="middle">{escape(titel)}</text>')
    s.append("</svg>")
    s.append('<div class="legende">' + "".join(
        f'<span><i class="{k} block"></i>{escape(n)}</span>' for n, k in gesehen.items()) + "</div>")
    return Markup("".join(s))


def kreis(teile: list[Teil], *, mitte: str = "") -> Markup:
    """Ringdiagramm mit Legende und Prozentanteilen."""
    import math
    teile = [t for t in teile if t.wert > 0]
    gesamt = float(sum((t.wert for t in teile), NULL))
    if gesamt <= 0:
        return Markup('<p class="leise">Noch keine Werte für ein Diagramm.</p>')
    r, ri, cx, cy = 100, 62, 120, 120
    s = ['<div class="kreisbox"><svg viewBox="0 0 240 240" class="diagramm kreis" role="img">']
    winkel = -math.pi / 2
    for t in teile:
        anteil = float(t.wert) / gesamt
        if anteil >= 0.9999:
            s.append(f'<circle class="{t.klasse} voll" cx="{cx}" cy="{cy}" r="{(r + ri) / 2}" '
                     f'stroke-width="{r - ri}" fill="none"><title>{escape(t.name)}: 100 %</title></circle>')
            break
        w2 = winkel + anteil * 2 * math.pi
        gross = 1 if anteil > 0.5 else 0
        p = [(cx + r * math.cos(winkel), cy + r * math.sin(winkel)), (cx + r * math.cos(w2), cy + r * math.sin(w2)),
             (cx + ri * math.cos(w2), cy + ri * math.sin(w2)), (cx + ri * math.cos(winkel), cy + ri * math.sin(winkel))]
        s.append(f'<path class="{t.klasse}" d="M{p[0][0]:.2f},{p[0][1]:.2f} A{r},{r} 0 {gross} 1 {p[1][0]:.2f},'
                 f'{p[1][1]:.2f} L{p[2][0]:.2f},{p[2][1]:.2f} A{ri},{ri} 0 {gross} 0 {p[3][0]:.2f},{p[3][1]:.2f} Z">'
                 f'<title>{escape(t.name)}: {escape(euro(t.wert))} ({f"{anteil * 100:.1f}".replace(".", ",")} %)</title></path>')
        winkel = w2
    if mitte:
        s.append(f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" class="mitte">{escape(mitte)}</text>')
    s.append('</svg><table class="legende-tabelle">')
    for t in teile:
        name = f'<a href="{escape(t.link)}">{escape(t.name)}</a>' if t.link else escape(t.name)
        s.append(f'<tr><td><i class="{t.klasse} block"></i>{name}</td><td class="zahl">{escape(euro(t.wert))}</td>'
                 f'<td class="zahl leise">{f"{float(t.wert) / gesamt * 100:.1f}".replace(".", ",")} %</td></tr>')
    s.append("</table></div>")
    return Markup("".join(s))
