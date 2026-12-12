# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
# WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
"""The Schematic tab's half of the web session: what the page draws, the commands, the side panel.

``Session`` inherits this. The drawing and its rules are in ``solotrace.schematic``; here are only the
glue to undo, selection, status text and the background jobs.
"""
from __future__ import annotations

from typing import List, Optional

from .. import library, schematic as sch, symbols


class SchematicSession:
    view = "layout"                  # "layout" | "schematic"
    sch_fit = False                  # the page should fit the sheet in the window
    _then_route = False              # Place and route from sketch: route when placing is done

    # ------------------------------------------------------------------ what the page draws
    def sch_scene(self) -> dict:
        b = self.board
        sch.ensure(b)
        sc = sch.data(b)
        gs = sch.groups(b)
        node_pins = {}
        for g in gs:
            if len(g.pins) >= 2 or g.names:
                for p in g.pins:
                    node_pins[p] = True
        syms = []
        sel = self.sel.get("part") if self.view == "schematic" else None
        for ref in sorted(sc["symbols"], key=lambda r: (b.parts[r].part_id, r)):
            if ref not in b.parts:
                continue
            g = sch.geometry(b, ref)
            x0, y0, x1, y1 = g["bbox"]
            pl = b.parts[ref]
            d = b.get_def(pl.part_id)
            shapes = list(g["shapes"])
            shapes.append(["t", round((x0 + x1) / 2.0, 3), round(y0 - 0.55, 3),
                           ref if not pl.value else "%s  %s" % (ref, pl.value), "c", 0.7, "ref"])
            on_board = not (pl.x < 0 or pl.y < 0 or pl.x > b.width or pl.y > b.height)
            sy = sc["symbols"][ref]
            syms.append({"ref": ref, "kind": g["kind"], "bbox": list(g["bbox"]), "shapes": shapes,
                         "x": sy["x"], "y": sy["y"], "rot": sy.get("rot", 0), "mirror": sy.get("mirror", False),
                         "pins": {k: list(v) for k, v in g["pins"].items()}, "part": d.name,
                         "variants": g["variants"], "variant": sc["symbols"][ref].get("variant", ""),
                         "sel": ref == sel, "parked": not on_board,
                         "pinstate": {k: ("nc" if "%s.%s" % (ref, k) in sc["noconnect"]
                                          else "net" if node_pins.get("%s.%s" % (ref, k)) else "open")
                                      for k in g["pins"]}})
        sch.remember(b)
        outward = {}
        for sm in syms:
            for pad, pt in sm["pins"].items():
                outward[tuple(pt)] = None
        for ref in sc["symbols"]:
            if ref in b.parts:
                g = sch.geometry(b, ref)
                for pad, pt in g["pins"].items():
                    d = g["inward"][pad]
                    outward[tuple(pt)] = [-d[0], -d[1]]
        labels = [dict(lb, dir=outward.get((lb["x"], lb["y"]))) for lb in sc["labels"]]
        return {"symbols": syms, "wires": sc["wires"], "labels": labels, "style": sc["style"],
                "undrawn": sch.undrawn(b), "mismatch": len(sch.mismatch(b)),
                "sel_wire": self.sel.get("sch_wire", -1), "sel_label": self.sel.get("sch_label", -1),
                "fit": self.sch_fit, "parked": len(sch.parked(b))}

    # ------------------------------------------------------------------ view
    def set_view(self, view: str) -> None:
        if view not in ("layout", "schematic") or view == self.view:
            return
        self.view = view
        self.sel = {}
        self.armed = None
        self.tool = "select"
        if view == "schematic":
            if sch.ensure(self.board):
                self.touch()
            self.sch_fit = True
            self.status("Schematic: pick a part on the left and click the sheet, join pins with Wire, name nets with "
                        "Label. What you draw is the board's connection list.")
        else:
            self.status("Layout.")
        self.touch()

    # ------------------------------------------------------------------ selection
    def sch_select(self, kind: str, index: str) -> None:
        if kind == "part" and index in self.board.parts:
            self.sel = {"part": index}
        elif kind in ("wire", "label"):
            try:
                self.sel = {"sch_" + kind: int(index)}
            except (TypeError, ValueError):
                self.sel = {}
        else:
            self.sel = {}
        self.touch()

    # ------------------------------------------------------------------ edits (each is one undo step)
    def sch_add(self, pid: str, x: int, y: int, rot: int = 0, mirror: bool = False) -> Optional[str]:
        if pid not in self.lib:
            return "Pick a part in the list first."
        self.push_undo()
        if pid not in self.board.defs:
            self.board.defs[pid] = self.lib[pid]
        ref = sch.add_symbol(self.board, pid, x, y, rot=rot, mirror=mirror)
        self.sel = {"part": ref}
        self.status("Added %s. It waits beside the board until Place and route from sketch (or you) put it on." % ref)
        return None

    def sch_move(self, ref: str, x: int, y: int, rot=None, mirror=None) -> None:
        if ref not in self.board.parts:
            return
        self.push_undo()
        sch.move_symbol(self.board, ref, x, y, rot, mirror)
        self.sel = {"part": ref}

    def sch_turn(self, ref: str, what: str) -> None:
        if ref not in self.board.parts:
            return
        s = sch.data(self.board)["symbols"][ref]
        self.push_undo()
        if what == "mirror":
            sch.move_symbol(self.board, ref, s["x"], s["y"], None, not s.get("mirror", False))
        else:
            sch.move_symbol(self.board, ref, s["x"], s["y"], (s.get("rot", 0) + 90) % 360, None)

    def sch_wire(self, pts) -> None:
        self.push_undo()
        if sch.add_wire(self.board, pts):
            n = len(self.board.nets)
            self.status("Wire drawn. %d net(s) on the board." % n)
        else:
            self.undo.pop()

    def sch_label(self, x: int, y: int, net: str, kind: str) -> Optional[str]:
        net = (net or "").strip()
        if not net:
            return "Type a net name, for example GND or 5V."
        self.push_undo()
        sch.add_label(self.board, x, y, net, kind)
        return None

    def sch_rename_label(self, index: int, net: str) -> None:
        self.push_undo()
        sch.rename_label(self.board, index, net)

    def sch_variant(self, ref: str, variant: str) -> None:
        if ref in self.board.parts:
            self.push_undo()
            sch.set_variant(self.board, ref, variant)

    def sch_noconnect(self, pin: str) -> None:
        self.push_undo()
        sch.toggle_noconnect(self.board, pin)

    def sch_delete(self) -> None:
        s = self.sel
        if "part" in s and s["part"] in self.board.parts:
            self.push_undo()
            sch.remove_symbol(self.board, s["part"])
            self.status("Deleted %s from the schematic and the board." % s["part"])
        elif "sch_wire" in s:
            self.push_undo()
            sch.remove_wire(self.board, s["sch_wire"])
        elif "sch_label" in s:
            self.push_undo()
            sch.remove_label(self.board, s["sch_label"])
        self.sel = {}

    def sch_draw_all(self) -> None:
        self.push_undo()
        n = sch.draw_all(self.board)
        self.status("Drew %d net label(s) for connections that were only on the board." % n)

    def sch_sync(self) -> None:
        self.push_undo()
        n = sch.sync_to_board(self.board)
        self.status("The board now joins everything the drawing joins (%d connection(s) changed)." % n)

    def sch_style(self, style: str) -> None:
        self.push_undo()
        sc = sch.data(self.board)
        old = {r: dict(sch.geometry(self.board, r)["pins"]) for r in sc["symbols"] if r in self.board.parts}
        sc["style"] = "ansi" if style == "ansi" else "iec"
        with sch.edit(self.board):
            for r, o in old.items():
                new = sch.geometry(self.board, r)["pins"]
                sch._drag(sc, {o[p]: new[p] for p in o if p in new and o[p] != new[p]})

    # ------------------------------------------------------------------ place and route from the sketch
    def place_and_route(self) -> None:
        b = self.board
        if not b.nets:
            self.alert("Draw some wires first: a net needs at least two pins joined.")
            return
        bad = sch.mismatch(b)
        if bad:
            sch.sync_to_board(b)
        self._then_route = True
        self.auto_place(True)
        if self.job is None and self._then_route:         # it refused to start
            self._then_route = False

    # ------------------------------------------------------------------ the side panel
    def sch_panel(self) -> List[dict]:
        b = self.board
        s = self.sel
        if "part" in s and s["part"] in b.parts:
            ref = s["part"]
            pl = b.parts[ref]
            d = b.get_def(pl.part_id)
            sc = sch.data(b)["symbols"].get(ref, {})
            presets = library.pinout_presets(d)
            cur = b.pin_labels_of(ref)
            cur_txt = " ".join(cur.get(pd.name, ".") for pd in d.pads)
            cur_name = next((nm for nm, lab in presets if lab == cur), "(none)" if not cur else "Custom")
            out = [{"t": "head", "text": "%s  -  %s" % (ref, d.name)},
                   {"t": "entry", "label": "Value / type", "value": pl.value, "cmd": "set_value", "args": {"ref": ref},
                    "focus": True, "hint": "e.g. NE555, BC547, 10k, 100n. Shown next to the symbol and on the board."},
                   {"t": "select", "label": "Pin labels", "value": cur_name, "cmd": "pin_labels_preset", "args": {"ref": ref},
                    "options": ["(none)"] + [nm for nm, _lab in presets] + ["Custom"]},
                   {"t": "entry", "label": "Custom labels", "value": cur_txt if cur else "", "cmd": "pin_labels_text",
                    "args": {"ref": ref}, "hint": "In pin order, separated by spaces; '.' skips a pin. A transistor "
                                                  "with B C E or G D S labels gets its proper symbol."}]
            g = sch.geometry(b, ref)
            if g["variants"]:
                out.append({"t": "select", "label": "Symbol", "value": sc.get("variant") or g["variants"][0],
                            "cmd": "sch_variant", "args": {"ref": ref}, "options": list(g["variants"])})
            out.append({"t": "row", "items": [
                {"t": "button", "label": "Rotate (R)", "cmd": "sch_turn", "args": {"ref": ref, "what": "rot"}},
                {"t": "button", "label": "Mirror (M)", "cmd": "sch_turn", "args": {"ref": ref, "what": "mirror"}},
                {"t": "button", "label": "Delete", "cmd": "delete", "args": {}, "style": "red"}]})
            on = not (pl.x < 0 or pl.y < 0 or pl.x > b.width or pl.y > b.height)
            out.append({"t": "label", "muted": True,
                        "text": "On the board." if on else "Not on the board yet: it waits beside it. Place and route "
                                                          "from sketch puts it on."})
            return out
        if "sch_wire" in s:
            gs = sch.groups(b)
            g = next((g for g in gs if s["sch_wire"] in g.wires), None)
            net = b.net_of(sorted(g.pins)[0]) if g and g.pins else None
            txt = ("Net %s: %s" % (net.name, ", ".join(sorted(g.pins)))) if net else "Not joined to two pins yet."
            return [{"t": "head", "text": "Wire"}, {"t": "label", "text": txt},
                    {"t": "button", "label": "Delete wire", "cmd": "delete", "args": {}, "style": "red"}]
        if "sch_label" in s:
            labs = sch.data(b)["labels"]
            i = s["sch_label"]
            if i < len(labs):
                return [{"t": "head", "text": "Net label"},
                        {"t": "entry", "label": "Net name", "value": labs[i]["net"], "cmd": "sch_rename_label",
                         "args": {"index": i}, "focus": True,
                         "hint": "Every label with this name is one net, wherever it sits."},
                        {"t": "button", "label": "Delete label", "cmd": "delete", "args": {}, "style": "red"}]
        sc = sch.data(b)
        und = sch.undrawn(b)
        mis = len(sch.mismatch(b))
        out = [{"t": "head", "text": "Schematic of %s" % b.name},
               {"t": "label", "text": "%d symbol(s), %d wire(s), %d label(s). %d net(s) on the board."
                                      % (len(sc["symbols"]), len(sc["wires"]), len(sc["labels"]), len(b.nets))},
               {"t": "label", "muted": True,
                "text": "Wire: click pin, click corners, click a pin to finish (double-click or Enter also finish). "
                        "Label: names a net, same name = same net. Everything you draw edits the board's connections."},
               {"t": "button", "label": "Place and route from sketch", "cmd": "place_and_route", "args": {},
                "style": "accent"}]
        np = len(sch.parked(b))
        if np:
            out.append({"t": "label", "muted": True,
                        "text": "%d part(s) are not on the board yet (they wait beside it). Place and route from sketch "
                                "puts them on and routes the board." % np})
        if und:
            out.append({"t": "label", "warn": True,
                        "text": "%d connection(s) exist on the board but are not drawn (dashed yellow lines)." % len(und)})
            out.append({"t": "button", "label": "Draw them as net labels", "cmd": "sch_draw_all", "args": {}})
        if mis:
            out.append({"t": "label", "warn": True,
                        "text": "%d drawn connection(s) are not on the board (the layout was changed after they were "
                                "drawn)." % mis})
            out.append({"t": "button", "label": "Make the board match the drawing", "cmd": "sch_sync", "args": {}})
        out.append({"t": "radio", "label": "Symbols", "value": sc["style"], "cmd": "sch_style", "args": {},
                    "options": [["iec", "IEC (box resistor)"], ["ansi", "US (zig-zag resistor)"]]})
        return out
