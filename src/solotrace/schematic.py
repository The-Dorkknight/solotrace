# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
# WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
"""The schematic: a drawing that edits the board's connections.

The board's nets stay the one list of what connects to what. The schematic only stores a drawing (where
each symbol sits, the wires and the net labels). Every edit here changes the drawing, works out which
pins were together before and which are now, and applies exactly that difference to ``board.nets``:
drawing a wire joins pins, deleting it splits them again. Connections that exist only on the board (made
with the layout Wire tool) are never touched by an edit that does not concern them; they show up in the
schematic as dashed lines until they are drawn.

``board.schematic`` (saved in the file)::

    {"symbols": {"R1": {"x": 12, "y": 8, "rot": 0, "mirror": false, "variant": ""}},
     "wires":   [[[x, y], [x, y], ...], ...],           # polylines; whole numbers (1 unit = 2.54 mm)
     "labels":  [{"x": 4, "y": 2, "net": "5V", "kind": "net" | "power"}],
     "noconnect": ["U1.5"],
     "style": "iec" | "ansi"}

Two things touch when they are on the same point, or when the end of a wire (or a pin, or a label) lies on
the inside of another wire. Wires that merely cross do not join. Labels with the same name are one net.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

from . import symbols
from .board import Board

Pt = Tuple[int, int]
GAP = 2                                   # units kept between symbols when they are laid out
POWER_NAMES = ("GND", "VCC", "VDD", "VSS", "VIN", "VBUS", "3V3", "3.3V", "5V", "9V", "12V", "24V", "V+", "V-")


# ---------------------------------------------------------------------------------------- the data
def data(board: Board) -> dict:
    """board.schematic with every key present."""
    sc = getattr(board, "schematic", None)
    if not isinstance(sc, dict):
        sc = {}
        board.schematic = sc
    sc.setdefault("symbols", {})
    sc.setdefault("wires", [])
    sc.setdefault("labels", [])
    sc.setdefault("noconnect", [])
    sc.setdefault("style", "iec")
    return sc


def is_empty(board: Board) -> bool:
    sc = getattr(board, "schematic", None)
    return not sc or not (sc.get("symbols") or sc.get("wires") or sc.get("labels"))


def clean(raw) -> dict:
    """A schematic section read from a file, made safe (whole numbers, known keys only)."""
    out = {"symbols": {}, "wires": [], "labels": [], "noconnect": [], "style": "iec"}
    if not isinstance(raw, dict):
        return out
    for ref, s in (raw.get("symbols") or {}).items():
        try:
            out["symbols"][str(ref)] = {"x": int(round(float(s["x"]))), "y": int(round(float(s["y"]))),
                                        "rot": (int(s.get("rot", 0)) // 90 * 90) % 360,
                                        "mirror": bool(s.get("mirror", False)), "variant": str(s.get("variant", ""))}
        except (KeyError, TypeError, ValueError):
            continue
    for w in raw.get("wires") or []:
        try:
            pts = [[int(round(float(p[0]))), int(round(float(p[1])))] for p in w]
        except (TypeError, ValueError, IndexError):
            continue
        pts = _dedupe(pts)
        if len(pts) >= 2:
            out["wires"].append(pts)
    for lb in raw.get("labels") or []:
        try:
            nm = str(lb["net"]).strip()
            if nm:
                out["labels"].append({"x": int(round(float(lb["x"]))), "y": int(round(float(lb["y"]))), "net": nm,
                                      "kind": "power" if lb.get("kind") == "power" else "net"})
        except (KeyError, TypeError, ValueError):
            continue
    out["noconnect"] = [str(p) for p in raw.get("noconnect") or []]
    out["style"] = "ansi" if raw.get("style") == "ansi" else "iec"
    return out


def _dedupe(pts: List[List[int]]) -> List[List[int]]:
    """No repeated points, and no middle point that lies on the straight line between its neighbours."""
    out: List[List[int]] = []
    for p in pts:
        if not out or out[-1] != p:
            out.append(p)
    i = 1
    while i + 1 < len(out):
        a, b, c = out[i - 1], out[i], out[i + 1]
        if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) == 0 \
                and (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) > 0:
            del out[i]
        else:
            i += 1
    return out


# ---------------------------------------------------------------------------------------- symbols
def _sym_for(board: Board, ref: str) -> symbols.Sym:
    sc = data(board)
    pl = board.parts[ref]
    d = board.get_def(pl.part_id)
    var = sc["symbols"].get(ref, {}).get("variant", "")
    return symbols.choose(pl.part_id, d.prefix, [p.name for p in d.pads], board.pin_labels_of(ref),
                          d.name, var, sc.get("style", "iec"))


def geometry(board: Board, ref: str) -> dict:
    """The placed drawing of a part: shapes, pins {pad: (x, y)}, bbox, plus kind and variants."""
    sc = data(board)
    s = sc["symbols"][ref]
    sym = _sym_for(board, ref)
    g = symbols.place(sym, s["x"], s["y"], s.get("rot", 0), s.get("mirror", False))
    g["kind"] = sym.kind
    g["variants"] = list(sym.variants)
    return g


def pin_positions(board: Board) -> Dict[str, Pt]:
    out: Dict[str, Pt] = {}
    for ref in data(board)["symbols"]:
        if ref in board.parts:
            for pad, p in geometry(board, ref)["pins"].items():
                out[ref + "." + pad] = p
    return out


def ensure(board: Board) -> bool:
    """Give every part a symbol and drop symbols of parts that are gone. True if anything changed."""
    sc = data(board)
    changed = False
    for ref in [r for r in sc["symbols"] if r not in board.parts]:
        del sc["symbols"][ref]
        changed = True
    boxes = [geometry(board, r)["bbox"] for r in sc["symbols"]]
    for ref in sorted(board.parts, key=lambda r: (board.parts[r].part_id, r)):
        if ref in sc["symbols"]:
            continue
        sc["symbols"][ref] = {"x": 0, "y": 0, "rot": 0, "mirror": False, "variant": ""}
        g = geometry(board, ref)
        x, y = _free_spot(boxes, g["bbox"])
        sc["symbols"][ref].update(x=x, y=y)
        boxes.append(geometry(board, ref)["bbox"])
        changed = True
    return changed


def _free_spot(boxes, bbox, width: int = 80) -> Pt:
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    y = 4
    while y < 4000:
        x = 4
        while x < width:
            bx0, by0 = x + bbox[0] - GAP, y + bbox[1] - GAP - 1
            bx1, by1 = x + bbox[2] + GAP, y + bbox[3] + GAP
            if not any(bx0 < b[2] and bx1 > b[0] and by0 < b[3] and by1 > b[1] for b in boxes):
                return (x, y)
            x += 2
        y += 2
    return (4, y)


# ---------------------------------------------------------------------------------------- connectivity
class _UF:
    def __init__(self) -> None:
        self.p: Dict = {}

    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def _on_inside(p: Pt, a: Pt, b: Pt) -> bool:
    """p lies on the segment a-b strictly between its ends (whole numbers, horizontal, vertical or diagonal)."""
    if p == a or p == b:
        return False
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    if cross != 0:
        return False
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


class Group:
    """Things that are one electrical node in the drawing."""
    def __init__(self) -> None:
        self.pins: Set[str] = set()
        self.names: List[str] = []              # label names on it, in drawing order
        self.power = False
        self.wires: Set[int] = set()            # indexes of the wires in it
        self.labels: Set[int] = set()           # indexes of the labels in it


def groups(board: Board) -> List[Group]:
    """Every node of the drawing (also those with one pin or none), found by union-find."""
    sc = data(board)
    uf = _UF()
    at: Dict[Pt, list] = {}
    pins = pin_positions(board)
    for pin, p in pins.items():
        at.setdefault(p, []).append(("pin", pin))
        uf.find(("pin", pin))
    for wi, w in enumerate(sc["wires"]):
        for vi, v in enumerate(w):
            node = ("w", wi)
            uf.find(node)
            at.setdefault((v[0], v[1]), []).append(node)
    for li, lb in enumerate(sc["labels"]):
        node = ("l", li)
        uf.find(node)
        at.setdefault((lb["x"], lb["y"]), []).append(node)
        uf.union(node, ("name", lb["net"]))
    for nodes in at.values():
        for n in nodes[1:]:
            uf.union(nodes[0], n)
    # an end, a pin or a label lying on the inside of a wire joins that wire
    wires = [[(v[0], v[1]) for v in w] for w in sc["wires"]]
    if wires:
        probes: List[Tuple[Pt, tuple]] = []
        for pin, p in pins.items():
            probes.append((p, ("pin", pin)))
        for li, lb in enumerate(sc["labels"]):
            probes.append(((lb["x"], lb["y"]), ("l", li)))
        for wi, w in enumerate(wires):
            probes.append((w[0], ("w", wi)))
            probes.append((w[-1], ("w", wi)))
        for p, node in probes:
            for wj, w in enumerate(wires):
                if node == ("w", wj):
                    continue
                for a, b in zip(w, w[1:]):
                    if _on_inside(p, a, b):
                        uf.union(node, ("w", wj))
                        break
    by: Dict = {}
    for node in list(uf.p):
        r = uf.find(node)
        g = by.get(r)
        if g is None:
            g = by[r] = Group()
        if node[0] == "pin":
            g.pins.add(node[1])
        elif node[0] == "w":
            g.wires.add(node[1])
        elif node[0] == "l":
            g.labels.add(node[1])
            lb = sc["labels"][node[1]]
            if lb["net"] not in g.names:
                g.names.append(lb["net"])
            if lb.get("kind") == "power":
                g.power = True
    return list(by.values())


# ---------------------------------------------------------------------------------------- sync to the board
def _net_class(board: Board, name: str, power: bool) -> Optional[str]:
    if power or name.upper() in POWER_NAMES:
        return "Power" if "Power" in board.settings.classes else None
    return None


def _apply(board: Board, before: List[Group], after: List[Group]) -> None:
    """Make board.nets follow the change from ``before`` to ``after``."""
    pin_after: Dict[str, int] = {}
    for i, g in enumerate(after):
        if len(g.pins) >= 2:
            for p in g.pins:
                pin_after[p] = i
    for g in before:
        if len(g.pins) < 2:
            continue
        parts: Dict[object, List[str]] = {}
        for p in sorted(g.pins):
            parts.setdefault(pin_after.get(p, "alone:" + p), []).append(p)
        if len(parts) < 2:
            continue
        keep = max(parts.values(), key=lambda v: (len(v), _shares_board_net(board, v, g.pins)))
        for v in parts.values():
            if v is not keep:
                for p in v:
                    if board.has_pin(p):
                        board.disconnect(p)
    was = {(frozenset(g.pins), tuple(g.names)) for g in before}
    for g in after:
        pl = [p for p in sorted(g.pins) if board.has_pin(p)]
        if len(pl) < 2 or (frozenset(g.pins), tuple(g.names)) in was:
            continue                                  # unchanged: whatever the board says stays
        name = g.names[0] if g.names else None
        # an explicit name may only be passed when the group already sits on a net of that name; otherwise
        # connect() would join an unrelated net that happens to have the name
        hint = name if name and any(board.net_of(p) is not None and board.net_of(p).name == name for p in pl) else None
        for p in pl[1:]:
            if board.net_of(pl[0]) is None or board.net_of(p) is not board.net_of(pl[0]):
                board.connect(pl[0], p, net=hint)
        net = board.net_of(pl[0])
        if net is not None and name and net.name != name:
            other = board.nets.get(name)
            if other is not None and other is not net:
                board.rename_net(name, board.new_net_name())
            board.rename_net(net.name, name)
            net = board.nets[name]
        if net is not None:
            cls = _net_class(board, net.name, g.power)
            if cls and net.cls == "Signal" and name:
                net.cls = cls


def _shares_board_net(board: Board, part: List[str], group_pins: Set[str]) -> int:
    n = board.net_of(part[0]) if part else None
    return 1 if n is not None and any(p not in group_pins for p in n.pins) else 0


class edit:
    """``with edit(board): ...change the drawing...``: afterwards the board's nets follow."""
    def __init__(self, board: Board) -> None:
        self.b = board

    def __enter__(self):
        data(self.b)
        self.before = groups(self.b)
        return self

    def __exit__(self, et, ev, tb) -> bool:
        if et is None:
            after = groups(self.b)
            _apply(self.b, self.before, after)
            self.b.touch()
        return False


# ---------------------------------------------------------------------------------------- edits
def parking_spot(board: Board) -> Tuple[float, float]:
    """Where a part that exists only in the schematic waits: in columns to the right of the board."""
    out = [r for r, p in board.parts.items() if p.x > board.width or p.y > board.height or p.x < 0 or p.y < 0]
    n = len(out)
    return (board.width + 15 + 30 * (n // 6), 10 + 18 * (n % 6))


def add_symbol(board: Board, part_id: str, x: int, y: int, value: str = "", ref: Optional[str] = None,
               rot: int = 0, mirror: bool = False) -> str:
    """A new part, drawn at (x, y) and parked beside the board until Place and route (or you) put it on."""
    data(board)
    px, py = parking_spot(board)
    pl = board.add_part(part_id, px, py, ref=ref, value=value)
    sc = board.schematic
    sc["symbols"][pl.ref] = {"x": int(x), "y": int(y), "rot": rot % 360, "mirror": bool(mirror), "variant": ""}
    return pl.ref


def move_symbol(board: Board, ref: str, x: int, y: int, rot: Optional[int] = None,
                mirror: Optional[bool] = None) -> None:
    """Move / turn / mirror a symbol. Wires and labels that end on its pins go with it."""
    sc = data(board)
    s = sc["symbols"][ref]
    old = geometry(board, ref)["pins"]
    with edit(board):
        s["x"], s["y"] = int(x), int(y)
        if rot is not None:
            s["rot"] = rot % 360
        if mirror is not None:
            s["mirror"] = bool(mirror)
        new = geometry(board, ref)["pins"]
        _drag(sc, {old[p]: new[p] for p in old if old[p] != new[p]})


def _drag(sc: dict, moves: Dict[Pt, Pt]) -> None:
    """Move the wire ends and labels that sit on the points in ``moves``; keep wires square."""
    if not moves:
        return
    for lb in sc["labels"]:
        q = moves.get((lb["x"], lb["y"]))
        if q:
            lb["x"], lb["y"] = q
    for w in sc["wires"]:
        for end in (0, -1):
            old = tuple(w[end])
            q = moves.get(old)
            if q is None:
                continue
            nb = tuple(w[1] if end == 0 else w[-2])
            corner = None
            if len(w) >= 2:
                if nb[0] == old[0] and nb[1] != old[1] and q[0] != nb[0]:
                    corner = [nb[0], q[1]]
                elif nb[1] == old[1] and nb[0] != old[0] and q[1] != nb[1]:
                    corner = [q[0], nb[1]]
            if end == 0:
                w[0:1] = [list(q)] if corner is None else [list(q), corner]
            else:
                w[-1:] = [list(q)] if corner is None else [corner, list(q)]
        w[:] = _dedupe(w)


def set_variant(board: Board, ref: str, variant: str) -> None:
    sc = data(board)
    old = geometry(board, ref)["pins"]
    with edit(board):
        sc["symbols"][ref]["variant"] = variant
        new = geometry(board, ref)["pins"]
        _drag(sc, {old[p]: new[p] for p in old if p in new and old[p] != new[p]})


def remember(board: Board) -> None:
    """Note where every pin is drawn now (so a later change of pin labels can drag the wires along)."""
    board._sch_pins = {r: dict(geometry(board, r)["pins"]) for r in data(board)["symbols"] if r in board.parts}


def refresh_symbol(board: Board, ref: str) -> None:
    """After a part's pin labels changed the symbol may be a different one (a box became a transistor):
    wires and labels that were on its pins follow them."""
    sc = data(board)
    old = getattr(board, "_sch_pins", {}).get(ref)
    if ref not in sc["symbols"] or not old:
        return
    new = geometry(board, ref)["pins"]
    with edit(board):
        _drag(sc, {old[p]: new[p] for p in old if p in new and old[p] != new[p]})
    remember(board)


def mismatch(board: Board) -> List[Group]:
    """Drawn connections the board does not have (pins in one drawing node that sit on different board nets)."""
    out = []
    for g in groups(board):
        pl = [p for p in g.pins if board.has_pin(p)]
        if len(pl) >= 2:
            nets = {id(board.net_of(p)) if board.net_of(p) else None for p in pl}
            if len(nets) > 1 or None in nets:
                out.append(g)
    return out


def sync_to_board(board: Board) -> int:
    """Make the board join everything the drawing joins (never splits anything). Returns how many nodes changed."""
    bad = mismatch(board)
    if bad:
        _apply(board, [], bad)
        board.touch()
    return len(bad)


def remove_symbol(board: Board, ref: str) -> None:
    """Delete the part (board and drawing). Wires that ended on it stay, ending in the air."""
    sc = data(board)
    board.remove_part(ref)
    sc["symbols"].pop(ref, None)
    sc["noconnect"] = [p for p in sc["noconnect"] if not p.startswith(ref + ".")]
    board.touch()


def add_wire(board: Board, pts: Iterable[Iterable[int]]) -> bool:
    pl = _dedupe([[int(round(p[0])), int(round(p[1]))] for p in pts])
    if len(pl) < 2:
        return False
    with edit(board):
        data(board)["wires"].append(pl)
    return True


def remove_wire(board: Board, index: int) -> None:
    sc = data(board)
    if 0 <= index < len(sc["wires"]):
        with edit(board):
            del sc["wires"][index]


def add_label(board: Board, x: int, y: int, net: str, kind: str = "net") -> bool:
    net = net.strip()
    if not net:
        return False
    with edit(board):
        data(board)["labels"].append({"x": int(x), "y": int(y), "net": net,
                                      "kind": "power" if kind == "power" else "net"})
    return True


def remove_label(board: Board, index: int) -> None:
    sc = data(board)
    if 0 <= index < len(sc["labels"]):
        with edit(board):
            del sc["labels"][index]


def rename_label(board: Board, index: int, net: str) -> None:
    sc = data(board)
    net = net.strip()
    if net and 0 <= index < len(sc["labels"]):
        with edit(board):
            sc["labels"][index]["net"] = net


def toggle_noconnect(board: Board, pin: str) -> None:
    sc = data(board)
    if pin in sc["noconnect"]:
        sc["noconnect"].remove(pin)
    elif board.has_pin(pin):
        sc["noconnect"].append(pin)
    board.touch()


# ---------------------------------------------------------------------------------------- board-only connections
def undrawn(board: Board) -> List[dict]:
    """Connections that are on the board but not drawn: [{"net", "a": [x, y], "b": [x, y], "pins": [pa, pb]}]
    (one dashed line per drawing node that still has to be joined to the rest of its net)."""
    ensure(board)
    pos = pin_positions(board)
    node_of: Dict[str, int] = {}
    gs = groups(board)
    for i, g in enumerate(gs):
        for p in g.pins:
            node_of[p] = i
    out = []
    for net in board.nets.values():
        pins = [p for p in net.pins if p in pos]
        if len(pins) < 2:
            continue
        nodes: Dict[object, List[str]] = {}
        for p in pins:
            nodes.setdefault(node_of.get(p, ("solo", p)), []).append(p)
        if len(nodes) < 2:
            continue
        first = node_of.get(pins[0], ("solo", pins[0]))
        drawn = list(nodes.pop(first))
        while nodes:
            best = None
            for key, plist in nodes.items():
                for a in drawn:
                    for b in plist:
                        d = abs(pos[a][0] - pos[b][0]) + abs(pos[a][1] - pos[b][1])
                        if best is None or d < best[0]:
                            best = (d, a, b, key)
            _d, a, b, key = best
            out.append({"net": net.name, "a": list(pos[a]), "b": list(pos[b]), "pins": [a, b]})
            drawn.extend(nodes.pop(key))
    return out


def draw_net(board: Board, name: str) -> int:
    """Draw a board connection as net labels on its undrawn pins. Returns how many labels were added."""
    ensure(board)
    n = board.nets.get(name)
    if n is None:
        return 0
    pos = pin_positions(board)
    sc = data(board)
    have = {(lb["x"], lb["y"]) for lb in sc["labels"] if lb["net"] == name}
    node_of: Dict[str, int] = {}
    for i, g in enumerate(groups(board)):
        for p in g.pins:
            node_of[p] = i
    added = 0
    pins = [p for p in n.pins if p in pos]
    nodes = {node_of.get(p, p) for p in pins}
    if len(nodes) < 2:
        return 0
    with edit(board):
        for p in pins:
            if pos[p] not in have:
                sc["labels"].append({"x": pos[p][0], "y": pos[p][1], "net": name,
                                     "kind": "power" if name.upper() in POWER_NAMES else "net"})
                have.add(pos[p])
                added += 1
    return added


def draw_all(board: Board) -> int:
    n = 0
    for name in list(board.nets):
        n += draw_net(board, name)
    return n


def parked(board: Board) -> List[str]:
    """Parts that are not on the board yet (outside it), for Place and route from sketch."""
    return [r for r, p in board.parts.items()
            if p.x < 0 or p.y < 0 or p.x > board.width or p.y > board.height]
