# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
# WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
"""Schematic symbols: the drawing of each part, as lines, polygons, circles and text.

One unit is 2.54 mm. Every pin of every symbol sits on a whole number of units, and turning a symbol
in steps of 90 degrees keeps it so, so wires and pins always meet exactly. Y points down (screen
style), a turn of 90 degrees is clockwise.

A symbol is a ``Sym``: ``shapes`` (what to draw), ``pins`` (pad name -> x, y and the direction
pointing into the body) and ``kind``. ``place()`` turns it, mirrors it and moves it to a position.

Shapes:  ("l", [(x, y), ...])            open line
         ("p", [(x, y), ...], filled)    closed polygon
         ("c", x, y, r, filled)          circle
         ("t", x, y, text, anchor, size, role)   text, anchor "l", "r" or "c", role "ref" | "pin" | "num"
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

STYLES = ("iec", "ansi")
VARIANTS = {"q_bjt": ("npn", "pnp"), "q_mos": ("nmos", "pmos"), "d": ("diode", "zener"), "c": ("plain", "polar")}


class Sym:
    def __init__(self, kind: str) -> None:
        self.kind = kind                                           # resistor, capacitor, box, npn ...
        self.shapes: List[tuple] = []
        self.pins: Dict[str, Tuple[int, int, Tuple[int, int]]] = {}
        self.variants: Tuple[str, ...] = ()                        # what the user may toggle between

    def line(self, *pts) -> None:
        self.shapes.append(("l", [tuple(p) for p in pts]))

    def poly(self, pts, filled: bool = False) -> None:
        self.shapes.append(("p", [tuple(p) for p in pts], filled))

    def circle(self, x, y, r, filled: bool = False) -> None:
        self.shapes.append(("c", x, y, r, filled))

    def text(self, x, y, s, anchor="c", size=0.7, role="ref") -> None:
        self.shapes.append(("t", x, y, s, anchor, size, role))

    def pin(self, name: str, x: int, y: int, d: Tuple[int, int]) -> None:
        self.pins[name] = (x, y, d)


# --------------------------------------------------------------------------------------- transform
def tf(x: float, y: float, rot: int, mirror: bool) -> Tuple[float, float]:
    if mirror:
        x = -x
    for _ in range((rot // 90) % 4):
        x, y = -y, x
    return x, y


def place(sym: Sym, x: int, y: int, rot: int = 0, mirror: bool = False) -> dict:
    """The symbol turned, mirrored and moved: {"shapes", "pins": {pad: (x, y)}, "inward", "bbox"}."""
    def T(px, py):
        a, b = tf(px, py, rot, mirror)
        return (round(a + x, 4), round(b + y, 4))

    ex = round(tf(1, 0, rot, mirror)[0])               # which way local +x points on the sheet: -1, 0 or 1
    shapes = []
    xs: List[float] = []
    ys: List[float] = []
    for s in sym.shapes:
        k = s[0]
        if k == "l":
            pts = [T(*p) for p in s[1]]
            shapes.append(["l", pts])
            xs.extend(p[0] for p in pts)
            ys.extend(p[1] for p in pts)
        elif k == "p":
            pts = [T(*p) for p in s[1]]
            shapes.append(["p", pts, s[2]])
            xs.extend(p[0] for p in pts)
            ys.extend(p[1] for p in pts)
        elif k == "c":
            c = T(s[1], s[2])
            shapes.append(["c", c[0], c[1], s[3], s[4]])
            xs.extend((c[0] - s[3], c[0] + s[3]))
            ys.extend((c[1] - s[3], c[1] + s[3]))
        else:
            c = T(s[1], s[2])
            anchor = s[4]
            if anchor in ("l", "r") and s[6] in ("pin", "num"):
                if ex == 0:
                    anchor = "c"
                elif (anchor == "l") != (ex > 0):
                    anchor = "r" if anchor == "l" else "l"
            shapes.append(["t", c[0], c[1], s[3], anchor, s[5], s[6]])
    pins: Dict[str, Tuple[int, int]] = {}
    inward: Dict[str, Tuple[int, int]] = {}
    for name, (px, py, d) in sym.pins.items():
        a, b = T(px, py)
        pins[name] = (int(round(a)), int(round(b)))
        da, db = tf(d[0], d[1], rot, mirror)
        inward[name] = (int(round(da)), int(round(db)))
        xs.append(a)
        ys.append(b)
    bbox = (min(xs), min(ys), max(xs), max(ys)) if xs else (x, y, x, y)
    return {"shapes": shapes, "pins": pins, "inward": inward, "bbox": tuple(round(v, 3) for v in bbox)}


# --------------------------------------------------------------------------------------- helpers
def _arc(cx, cy, r, a0, a1, n=10):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def _arrow(sym: Sym, a, b, at: float, forward: bool = True, size: float = 0.45) -> None:
    """A filled arrow head on the line a-b, at fraction ``at`` of the way, pointing to b (or to a)."""
    ux, uy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(ux, uy) or 1.0
    ux, uy = ux / n, uy / n
    if not forward:
        ux, uy = -ux, -uy
    tx, ty = a[0] + (b[0] - a[0]) * at, a[1] + (b[1] - a[1]) * at
    bx, by = tx - ux * size, ty - uy * size
    px, py = -uy * size * 0.45, ux * size * 0.45
    sym.poly([(tx, ty), (bx + px, by + py), (bx - px, by - py)], True)


def _label(sym: Sym, text: str, x: float = 2.0, y: float = -1.4) -> None:
    if text:
        sym.text(x, y, text, "c", 0.7, "ref")


# --------------------------------------------------------------------------------------- two-pin parts
def _two(kind: str, pads: List[str]) -> Sym:
    s = Sym(kind)
    s.pin(pads[0], 0, 0, (1, 0))
    s.pin(pads[1], 4, 0, (-1, 0))
    return s


def resistor(pads, style="iec") -> Sym:
    s = _two("resistor", pads)
    if style == "ansi":
        s.line((0, 0), (1, 0), (1.25, -0.5), (1.75, 0.5), (2.25, -0.5), (2.75, 0.5), (3, 0), (4, 0))
    else:
        s.line((0, 0), (1, 0))
        s.poly([(1, -0.4), (3, -0.4), (3, 0.4), (1, 0.4)])
        s.line((3, 0), (4, 0))
    return s


def capacitor(pads, polar: bool = False) -> Sym:
    s = _two("capacitor", pads)
    s.variants = VARIANTS["c"]
    s.line((0, 0), (1.8, 0))
    s.line((1.8, -1), (1.8, 1))
    if polar:
        s.line(*[(2.5 - 0.4 * (1 - t * t), t) for t in [i / 4.0 - 1 for i in range(9)]])
        s.line((2.1, 0), (4, 0))
        s.text(1.1, -0.7, "+", "c", 0.8, "num")
    else:
        s.line((2.2, -1), (2.2, 1))
        s.line((2.2, 0), (4, 0))
    return s


def inductor(pads) -> Sym:
    s = _two("inductor", pads)
    s.line((0, 0), (0.5, 0))
    for i in range(4):
        s.line(*_arc(0.5 + 0.75 * i + 0.375, 0, 0.375, 180, 360))
    s.line((3.5, 0), (4, 0))
    return s


def diode(pads, led: bool = False, zener: bool = False) -> Sym:
    """pads = [anode pad, cathode pad]; the anode is on the left."""
    s = _two("led" if led else "diode", pads)
    s.variants = VARIANTS["d"] if not led else ()
    s.line((0, 0), (1.5, 0))
    s.poly([(1.5, -0.8), (1.5, 0.8), (2.7, 0)], False)
    if zener and not led:
        s.line((2.4, -0.8), (2.7, -0.8), (2.7, 0.8), (3.0, 0.8))
    else:
        s.line((2.7, -0.8), (2.7, 0.8))
    s.line((2.7, 0), (4, 0))
    if led:
        for dx in (0.0, 0.7):
            a, b = (1.7 + dx, -1.0), (2.5 + dx, -1.9)
            s.line(a, b)
            _arrow(s, a, b, 1.0)
    return s


def fuse(pads) -> Sym:
    s = _two("fuse", pads)
    s.line((0, 0), (1, 0))
    s.poly([(1, -0.4), (3, -0.4), (3, 0.4), (1, 0.4)])
    s.line((1, 0), (3, 0))
    s.line((3, 0), (4, 0))
    return s


def crystal(pads) -> Sym:
    s = _two("crystal", pads)
    s.line((0, 0), (1.6, 0))
    s.line((1.6, -0.8), (1.6, 0.8))
    s.poly([(1.85, -0.6), (2.15, -0.6), (2.15, 0.6), (1.85, 0.6)])
    s.line((2.4, -0.8), (2.4, 0.8))
    s.line((2.4, 0), (4, 0))
    return s


def switch(pads) -> Sym:
    s = _two("switch", pads)
    s.line((0, 0), (1, 0))
    s.line((3, 0), (4, 0))
    s.circle(1, 0, 0.12, True)
    s.circle(3, 0, 0.12, True)
    s.line((1, 0), (2.9, -1.0))
    return s


def link(pads) -> Sym:
    s = _two("link", pads)
    s.line((0, 0), (4, 0))
    s.circle(0, 0, 0.12, True)
    s.circle(4, 0, 0.12, True)
    return s


def pot(pads, style="iec") -> Sym:
    s = Sym("pot")
    s.pin(pads[0], 0, 0, (1, 0))
    s.pin(pads[2], 4, 0, (-1, 0))
    s.pin(pads[1], 2, -2, (0, 1))
    if style == "ansi":
        s.line((0, 0), (1, 0), (1.25, -0.5), (1.75, 0.5), (2.25, -0.5), (2.75, 0.5), (3, 0), (4, 0))
    else:
        s.line((0, 0), (1, 0))
        s.poly([(1, -0.4), (3, -0.4), (3, 0.4), (1, 0.4)])
        s.line((3, 0), (4, 0))
    s.line((2, -2), (2, -0.6))
    _arrow(s, (2, -2), (2, -0.4), 1.0)
    return s


# --------------------------------------------------------------------------------------- transistors
ANY_Q = ("npn", "pnp", "nmos", "pmos")


def _numbers(s: Sym, g: str, d: str, e: str) -> None:
    """Pad numbers beside the three legs, for a transistor whose pinout is not known yet."""
    s.variants = ANY_Q
    s.text(0.2, -0.55, g, "l", 0.45, "num")
    s.text(3.35, -1.9, d, "l", 0.45, "num")
    s.text(3.35, 2.1, e, "l", 0.45, "num")


def bjt(b: str, c: str, e: str, pnp: bool = False, numbered: bool = False) -> Sym:
    """A transistor. ``numbered``: the pinout is not known, so the legs are in pad order and each shows
    its pad number instead of B, C or E (setting the pinout redraws it properly)."""
    s = Sym("pnp" if pnp else "npn")
    s.variants = VARIANTS["q_bjt"]
    s.pin(b, 0, 0, (1, 0))
    s.pin(c, 3, -2, (0, 1))
    s.pin(e, 3, 2, (0, -1))
    s.circle(1.9, 0, 2.0)
    s.line((0, 0), (1.4, 0))
    s.line((1.4, -1.0), (1.4, 1.0))
    s.line((1.4, -0.5), (3, -1.5), (3, -2))
    s.line((1.4, 0.5), (3, 1.5), (3, 2))
    if pnp:
        _arrow(s, (1.4, 0.5), (3, 1.5), 0.3, False)
    else:
        _arrow(s, (1.4, 0.5), (3, 1.5), 0.85, True)
    if numbered:
        _numbers(s, b, c, e)
    return s


def mosfet(g: str, d: str, sp: str, pch: bool = False, numbered: bool = False) -> Sym:
    s = Sym("pmos" if pch else "nmos")
    s.variants = VARIANTS["q_mos"]
    s.pin(g, 0, 0, (1, 0))
    s.pin(d, 3, -2, (0, 1))
    s.pin(sp, 3, 2, (0, -1))
    s.line((0, 0), (1, 0))
    s.line((1, -1), (1, 1))
    for y0, y1 in ((-1, -0.6), (-0.3, 0.3), (0.6, 1)):
        s.line((1.3, y0), (1.3, y1))
    s.line((1.3, -0.8), (3, -0.8), (3, -2))
    s.line((1.3, 0.8), (3, 0.8), (3, 2))
    s.line((1.3, 0), (2.4, 0), (2.4, 0.8))
    if pch:
        _arrow(s, (1.3, 0), (2.4, 0), 1.0, True)
    else:
        _arrow(s, (2.4, 0), (1.3, 0), 1.0, True)
    if numbered:
        _numbers(s, g, d, sp)
    return s


# --------------------------------------------------------------------------------------- the box
_SINGLE_ROW = ("HDR_1x", "TERM", "JSTXH", "BRK_", "ANT_WIRE")


def box(pads: List[str], names: Dict[str, str], title: str = "", one_row: bool = False, kind: str = "box") -> Sym:
    """A rectangle with the pins on its sides. Two-sided parts list pins like the chip itself:
    left side top to bottom, then the right side bottom to top."""
    s = Sym(kind)
    n = len(pads)
    if one_row or n <= 2:
        left, right = list(pads), []
    else:
        h = (n + 1) // 2
        left, right = list(pads[:h]), list(reversed(pads[h:]))
    rows = max(len(left), len(right), 1)
    longest = max([len(names.get(p, p)) for p in pads] + [1])
    width = max(4, 2 * int(math.ceil((longest * 0.62 * 2 + 1.0) / 2.0)))
    x0, x1 = 2, 2 + width
    s.poly([(x0, -1), (x1, -1), (x1, rows), (x0, rows)])
    for i, p in enumerate(left):
        s.pin(p, 0, i, (1, 0))
        s.line((0, i), (x0, i))
        s.text(x0 + 0.3, i + 0.25, names.get(p, p), "l", 0.62, "pin")
        if p in names and names[p] != p:
            s.text(0.9, i - 0.18, p, "c", 0.45, "num")
    for i, p in enumerate(right):
        s.pin(p, x1 + 2, i, (-1, 0))
        s.line((x1, i), (x1 + 2, i))
        s.text(x1 - 0.3, i + 0.25, names.get(p, p), "r", 0.62, "pin")
        if p in names and names[p] != p:
            s.text(x1 + 1.1, i - 0.18, p, "c", 0.45, "num")
    return s


# --------------------------------------------------------------------------------------- choosing
def choose(part_id: str, prefix: str, pads: List[str], labels: Dict[str, str], name: str = "",
           variant: str = "", style: str = "iec") -> Sym:
    """The symbol for a part: a drawn one for the usual two- and three-pin parts, else a box."""
    n = len(pads)
    lab = {k: v for k, v in labels.items() if k in pads}
    inv = {v: k for k, v in lab.items()}
    up = part_id.upper()
    if n == 2:
        if prefix == "R":
            return resistor(pads, style)
        if prefix == "C":
            plus = inv.get("+")
            polar = variant == "polar" or (variant != "plain" and bool(plus))
            order = [plus, [p for p in pads if p != plus][0]] if plus else list(pads)
            return capacitor(order, polar)
        if prefix == "L":
            return inductor(pads)
        if prefix in ("D", "LED"):
            a, k = inv.get("A"), inv.get("K")
            order = [a, k] if a and k and a != k else [pads[1], pads[0]]
            return diode(order, led=prefix == "LED" or up.startswith("LED"), zener=variant == "zener")
        if prefix == "F":
            return fuse(pads)
        if prefix == "X":
            return crystal(pads)
        if prefix == "SW":
            return switch(pads)
        if prefix == "W":
            return link(pads)
    if n == 3 and prefix == "RV":
        return pot(pads, style)
    if n == 3 and prefix == "Q":
        if {"B", "C", "E"} <= set(inv):
            return bjt(inv["B"], inv["C"], inv["E"], pnp=variant == "pnp")
        if {"G", "D", "S"} <= set(inv):
            return mosfet(inv["G"], inv["D"], inv["S"], pch=variant == "pmos")
        # no pinout set yet: still a transistor, legs in pad order and marked with their pad numbers
        if variant in ("nmos", "pmos"):
            return mosfet(pads[0], pads[1], pads[2], pch=variant == "pmos", numbered=True)
        return bjt(pads[0], pads[1], pads[2], pnp=variant == "pnp", numbered=True)
    names = {p: lab.get(p, p) for p in pads}
    return box(pads, names, one_row=part_id.startswith(_SINGLE_ROW) or prefix in ("J", "TP"))
