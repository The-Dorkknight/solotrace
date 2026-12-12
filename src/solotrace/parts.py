# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Part definitions: pads, outlines, and how a pad turns into copper.

Pin 1 of every part sits at the part origin (0, 0), like most PCB tools, so the
part snaps to the grid by its first pin. Y points up, so a DIP's pin 1 is the
top-left pad and the rest of the left column runs downwards (negative Y).

Pad styles:
  tht   - normal drilled pad
  dead  - "deadbug": no hole, a longer copper pad that sticks outwards so the
          lead can be bent flat and soldered on the copper surface
  mixed - drilled pad plus the extra deadbug copper tab
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .geom import Cap, Poly, octagon_rect, place_point, place_vec

STYLES = ("tht", "dead", "mixed")
FIXED_STYLE_KINDS = ("hole", "strip", "antenna")      # parts that ignore the through-hole / deadbug choice
PAD_SHAPES = ("round", "oval", "rect")


@dataclass
class PadDef:
    name: str
    x: float
    y: float
    shape: str = "round"        # round | oval | rect
    w: float = 1.8
    h: float = 1.8
    drill: float = 0.9
    chamfer: float = 0.3        # corner cut for 'rect' pads (no square corners anywhere)
    holes: tuple = ()           # when set, these ((x, y), ...) in part coordinates are ALL the holes of the pad
                                # (the one at the pad centre is not drilled). A long pad with several holes is
                                # ONE pin: a strip of connection points.

    def to_dict(self) -> dict:
        d = {"n": self.name, "x": self.x, "y": self.y, "shape": self.shape,
             "w": self.w, "h": self.h, "drill": self.drill, "chamfer": self.chamfer}
        if self.holes:
            d["holes"] = [[float(x), float(y)] for x, y in self.holes]
        return d

    @staticmethod
    def from_dict(d: dict) -> "PadDef":
        return PadDef(name=str(d["n"]), x=float(d["x"]), y=float(d["y"]),
                      shape=d.get("shape", "round"), w=float(d.get("w", 1.8)),
                      h=float(d.get("h", d.get("w", 1.8))), drill=float(d.get("drill", 0.9)),
                      chamfer=float(d.get("chamfer", 0.3)),
                      holes=tuple((float(h[0]), float(h[1])) for h in d.get("holes", ())))


@dataclass
class PartDef:
    id: str
    name: str
    category: str
    prefix: str = "U"
    pads: List[PadDef] = field(default_factory=list)
    # silkscreen / placement outline, part-local coordinates:
    #   ("line", x1, y1, x2, y2)  ("rect", x0, y0, x1, y1)  ("circle", cx, cy, r)
    #   ("arc", cx, cy, r, start_deg, end_deg)   counter-clockwise
    outline: List[tuple] = field(default_factory=list)
    court: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)   # body rectangle x0,y0,x1,y1
    kind: str = "part"          # part | link (wire link) | hole (mounting hole) | pad (solder pad) | smd
                                # | strip (a bar of copper with several holes, one pin: always through-hole + flat solder)
                                # | antenna (a PCB antenna: pad strokes + a keep-out area; always through-hole + flat solder)
                                # smd: surface-mount, lives on the COPPER side; pads are copper only, no hole
    dead_dir: Tuple[float, float] = (0.0, -1.0)   # deadbug direction for pads at the centroid
    note: str = ""
    # copper lines that belong to a pad: ``(pad_name, ((x, y), ...), width)`` in part coordinates. They are
    # the same copper as the pad (same net, same owner), drawn as round-ended lines: a PCB antenna's trace.
    strokes: List[tuple] = field(default_factory=list)
    # keep-out rectangles ``(x0, y0, x1, y1)`` in part coordinates: no copper of any other part, trace, via,
    # jumper or island, and no ground fill or back-side plane, inside them (an antenna's clear area).
    keepouts: List[tuple] = field(default_factory=list)
    # pad pairs that are one net from the moment the part is placed, e.g. a coil's inner end and its wire landing
    ties: List[tuple] = field(default_factory=list)
    # pin-function labels that come with the part (pad name -> label), e.g. read from a datasheet
    labels: Dict[str, str] = field(default_factory=dict)

    def centroid(self) -> Tuple[float, float]:
        if not self.pads:
            return (0.0, 0.0)
        return (sum(p.x for p in self.pads) / len(self.pads),
                sum(p.y for p in self.pads) / len(self.pads))

    def pad(self, name: str) -> Optional[PadDef]:
        for p in self.pads:
            if p.name == name:
                return p
        return None

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "category": self.category, "prefix": self.prefix,
                "pads": [p.to_dict() for p in self.pads],
                "outline": [list(o) for o in self.outline],
                "court": list(self.court), "kind": self.kind,
                "dead_dir": list(self.dead_dir), "note": self.note,
                **({"strokes": [{"pad": n, "w": w, "pts": [[x, y] for x, y in pts]} for n, pts, w in self.strokes]}
                   if self.strokes else {}),
                **({"keepouts": [list(k) for k in self.keepouts]} if self.keepouts else {}),
                **({"ties": [list(t) for t in self.ties]} if self.ties else {}),
                **({"labels": dict(self.labels)} if self.labels else {})}

    @staticmethod
    def from_dict(d: dict) -> "PartDef":
        return PartDef(
            id=d["id"], name=d.get("name", d["id"]), category=d.get("category", "Custom"),
            prefix=d.get("prefix", "U"),
            pads=[PadDef.from_dict(p) for p in d.get("pads", [])],
            outline=[tuple(o) for o in d.get("outline", [])],
            court=tuple(d.get("court", (0, 0, 0, 0))),      # type: ignore[arg-type]
            kind=d.get("kind", "part"),
            dead_dir=tuple(d.get("dead_dir", (0.0, -1.0))),  # type: ignore[arg-type]
            note=d.get("note", ""),
            strokes=[(str(k["pad"]), tuple((float(x), float(y)) for x, y in k["pts"]), float(k["w"]))
                     for k in d.get("strokes", [])],
            keepouts=[tuple(float(v) for v in k) for k in d.get("keepouts", [])],
            ties=[(str(t[0]), str(t[1])) for t in d.get("ties", [])],
            labels={str(k): str(v) for k, v in (d.get("labels") or {}).items()})


def body_copper(part: PartDef, net, tag: tuple, ox: float, oy: float, rot: int = 0, flip: bool = False) -> list:
    """Copper lines of a part that belong to no pad (strokes named "*"): a coil's spiral. They carry their own
    net, so the pads they touch keep the nets you gave them."""
    out = []
    for sname, spts, sw in part.strokes:
        if sname == "*":
            pp = [place_point(q, ox, oy, rot, flip) for q in spts]
            for a, c in zip(pp, pp[1:]):
                out.append(Cap(a[0], a[1], c[0], c[1], sw / 2.0, net, tag))
    return out


# --------------------------------------------------------------------------
# deadbug geometry
# --------------------------------------------------------------------------
DEAD_EXT = 2.2      # extra copper length beyond the normal pad, mm
DEAD_WIDTH = 1.8    # width of the deadbug pad, mm


def dead_geom(part: PartDef, pad: PadDef, clearance: float = 0.3,
              ext: float = DEAD_EXT, width: float = DEAD_WIDTH) -> Tuple[float, float, float, float]:
    """Deadbug pad as (w, h, dx, dy): size of the oval and offset of its centre from the pad.

    The copper extends away from the part centre so the lead folds outwards. The width
    is clamped so neighbouring deadbug pads keep their clearance.
    """
    cx, cy = part.centroid()
    vx, vy = pad.x - cx, pad.y - cy
    # How many pads share this pad's row (same y) or column (same x)?
    in_row = sum(1 for q in part.pads if abs(q.y - pad.y) < 1e-6)
    in_col = sum(1 for q in part.pads if abs(q.x - pad.x) < 1e-6)
    if in_row >= 3 and in_col < 3:
        # a row of pads: leads must fold across the row, never along it
        horizontal = False
        sgn = vy if abs(vy) > 1e-6 else part.dead_dir[1]
        dx, dy = 0.0, (1.0 if sgn > 0 else -1.0)
    elif in_col >= 3 and in_row < 3:
        horizontal = True
        sgn = vx if abs(vx) > 1e-6 else part.dead_dir[0]
        dx, dy = (1.0 if sgn > 0 else -1.0), 0.0
    elif abs(vx) < 1e-6 and abs(vy) < 1e-6:
        dx, dy = part.dead_dir
        horizontal = abs(dx) > 0.5
    elif abs(vx) >= abs(vy):
        dx, dy = (1.0 if vx > 0 else -1.0), 0.0
        horizontal = True
    else:
        dx, dy = 0.0, (1.0 if vy > 0 else -1.0)
        horizontal = False
    # closest neighbouring pad measured across the outward axis, within reach
    perp_min = 1e9
    for q in part.pads:
        if q is pad:
            continue
        if horizontal:
            along, perp = abs(q.x - pad.x), abs(q.y - pad.y)
        else:
            along, perp = abs(q.y - pad.y), abs(q.x - pad.x)
        if along < ext + 2.0 and perp > 1e-6:
            perp_min = min(perp_min, perp)
    wd = width
    if perp_min < 1e8:
        wd = max(1.0, min(width, perp_min - clearance))
    if horizontal:
        return (pad.w + ext, max(wd, 1.0), dx * ext / 2.0, 0.0)
    return (max(wd, 1.0), pad.h + ext, 0.0, dy * ext / 2.0)


def _shape_from_wh(cx: float, cy: float, w: float, h: float, shape: str, chamfer: float,
                   ox: float, oy: float, rot: int, flip: bool, net, tag):
    """Build a Cap or Poly in board coordinates for a pad of size w x h centred at local (cx,cy)."""
    if shape == "rect":
        pts = octagon_rect(cx, cy, w, h, chamfer)
        pts = [place_point(p, ox, oy, rot, flip) for p in pts]
        return Poly(pts, net, tag)
    if abs(w - h) < 1e-9:
        c = place_point((cx, cy), ox, oy, rot, flip)
        return Cap(c[0], c[1], c[0], c[1], w / 2.0, net, tag)
    if w > h:
        a = place_point((cx - (w - h) / 2.0, cy), ox, oy, rot, flip)
        b = place_point((cx + (w - h) / 2.0, cy), ox, oy, rot, flip)
        return Cap(a[0], a[1], b[0], b[1], h / 2.0, net, tag)
    a = place_point((cx, cy - (h - w) / 2.0), ox, oy, rot, flip)
    b = place_point((cx, cy + (h - w) / 2.0), ox, oy, rot, flip)
    return Cap(a[0], a[1], b[0], b[1], w / 2.0, net, tag)


def pad_extra_drills(part: PartDef, pad: PadDef, style: str, ox: float, oy: float,
                     rot: int = 0, flip: bool = False) -> list:
    """The holes after the first of a multi-hole pad as ``(x, y, diameter)`` in board coordinates."""
    if not pad.holes or pad.drill <= 0 or part.kind == "smd":
        return []
    if style == "dead" and part.kind not in FIXED_STYLE_KINDS:
        return []
    out = []
    for hx, hy in pad.holes[1:]:
        p = place_point((hx, hy), ox, oy, rot, flip)
        out.append((p[0], p[1], pad.drill))
    return out


def pad_copper(part: PartDef, pad: PadDef, style: str, ox: float, oy: float,
               rot: int = 0, flip: bool = False, net: Optional[str] = None,
               tag: Optional[tuple] = None, clearance: float = 0.3):
    """Copper for one placed pad.

    Returns ``(shapes, drill, centre)`` where ``drill`` is ``(x, y, diameter)`` or None
    for a drill-free deadbug pad and ``centre`` is the board position of the pad's pin.
    """
    centre = place_point((pad.x, pad.y), ox, oy, rot, flip)
    shapes = []
    drill = None
    for sname, spts, sw in part.strokes:
        if sname == pad.name:
            # the tag gets a 4th item so the pin lock and the router can tell antenna copper from the pad itself
            stag = tuple(tag) + ("ant",) if tag else None
            pp = [place_point(q, ox, oy, rot, flip) for q in spts]
            for a, c in zip(pp, pp[1:]):
                shapes.append(Cap(a[0], a[1], c[0], c[1], sw / 2.0, net, stag))
    if part.kind == "smd":
        # an SMD pad is exactly its land: no hole, no deadbug tab, whatever the part's pad style
        shapes.append(_shape_from_wh(pad.x, pad.y, pad.w, pad.h, pad.shape, pad.chamfer,
                                     ox, oy, rot, flip, net, tag))
        return shapes, None, centre
    if style in ("tht", "mixed") or part.kind in FIXED_STYLE_KINDS:
        shapes.append(_shape_from_wh(pad.x, pad.y, pad.w, pad.h, pad.shape, pad.chamfer,
                                     ox, oy, rot, flip, net, tag))
        if pad.drill > 0:
            if pad.holes:
                h0 = place_point(pad.holes[0], ox, oy, rot, flip)
                drill = (h0[0], h0[1], pad.drill)
            else:
                drill = (centre[0], centre[1], pad.drill)
    if style in ("dead", "mixed") and part.kind not in FIXED_STYLE_KINDS:
        w, h, dx, dy = dead_geom(part, pad, clearance)
        shapes.append(_shape_from_wh(pad.x + dx, pad.y + dy, w, h, "oval", 0.0,
                                     ox, oy, rot, flip, net, tag))
    return shapes, drill, centre
