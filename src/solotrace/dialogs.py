# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Dialogs: board settings, footprint wizard (custom parts), laser export."""
from __future__ import annotations

import bisect
import json
import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from . import coil as coilmod, datasheet as dsmod, library
from .board import Board
from .laser import (LaserOptions, MODES, PHECDA_AREA, frame_gcode, generate, speed_power_card, trace_ladder_card)
from .parts import PadDef, PartDef


def _num(var: tk.StringVar, lo: float, hi: float, name: str) -> float:
    try:
        v = float(var.get())
    except ValueError:
        raise ValueError("%s must be a number." % name)
    if not (lo <= v <= hi):
        raise ValueError("%s must be between %g and %g." % (name, lo, hi))
    return v


class SettingsDialog:
    def __init__(self, app) -> None:
        self.app = app
        b = app.board
        st = b.settings
        d = self.d = tk.Toplevel(app.root)
        d.title("Board size and rules")
        d.transient(app.root)
        self.vars: Dict[str, tk.StringVar] = {}
        rows = [("name", "Board name", b.name), ("width", "Width (mm)", b.width), ("height", "Height (mm)", b.height),
                ("clearance", "Copper to copper gap (mm)", st.clearance), ("min_trace", "Thinnest trace (mm)", st.min_trace),
                ("edge_clearance", "Copper to board edge (mm)", st.edge_clearance),
                ("chamfer_factor", "Corner cut = this x trace width", st.chamfer_factor),
                ("chamfer_min", "Smallest corner cut (mm)", st.chamfer_min),
                ("jumper_min", "Shortest jumper (mm)", st.jumper_min), ("jumper_max", "Longest jumper (mm)", st.jumper_max),
                ("copper_oz", "Copper weight (oz)", st.copper_oz), ("temp_rise", "Allowed temperature rise (C)", st.temp_rise)]
        for i, (k, label, val) in enumerate(rows):
            ttk.Label(d, text=label).grid(row=i, column=0, sticky="w", padx=8, pady=2)
            v = tk.StringVar(value=str(val))
            ttk.Entry(d, textvariable=v, width=14).grid(row=i, column=1, padx=8, pady=2)
            self.vars[k] = v
        r = len(rows)
        ttk.Label(d, text="Net classes (name = width mm)").grid(row=r, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 0))
        self.cls = tk.Text(d, width=34, height=5)
        self.cls.grid(row=r + 1, column=0, columnspan=2, padx=8)
        self.cls.insert("1.0", "\n".join("%s = %g" % kv for kv in st.classes.items()))
        ttk.Label(d, text="Every trace width is limited to 0.4 to 10 mm. A 90 degree trace corner cannot be made.",
                  wraplength=330, justify="left").grid(row=r + 2, column=0, columnspan=2, padx=8, pady=4)
        ttk.Button(d, text="Apply", command=self.apply).grid(row=r + 3, column=0, columnspan=2, pady=8)

    def apply(self) -> None:
        b = self.app.board
        st = b.settings
        try:
            w = _num(self.vars["width"], 10, 400, "Width")
            h = _num(self.vars["height"], 10, 400, "Height")
            vals = {"clearance": _num(self.vars["clearance"], 0.1, 2, "Gap"),
                    "min_trace": _num(self.vars["min_trace"], 0.2, 2, "Thinnest trace"),
                    "edge_clearance": _num(self.vars["edge_clearance"], 0, 5, "Edge distance"),
                    "chamfer_factor": _num(self.vars["chamfer_factor"], 0.5, 4, "Corner factor"),
                    "chamfer_min": _num(self.vars["chamfer_min"], 0.3, 5, "Smallest corner cut"),
                    "jumper_min": _num(self.vars["jumper_min"], 2.54, 30, "Shortest jumper"),
                    "jumper_max": _num(self.vars["jumper_max"], 5.08, 40, "Longest jumper"),
                    "copper_oz": _num(self.vars["copper_oz"], 0.5, 4, "Copper weight"),
                    "temp_rise": _num(self.vars["temp_rise"], 1, 60, "Temperature rise")}
            classes: Dict[str, float] = {}
            for line in self.cls.get("1.0", "end").splitlines():
                if "=" in line:
                    k, _, v = line.partition("=")
                    classes[k.strip()] = max(0.4, min(10.0, float(v)))
            if not classes:
                raise ValueError("Add at least one net class.")
        except ValueError as exc:
            messagebox.showerror("SoloTrace", str(exc), parent=self.d)
            return
        self.app.push_undo()
        b.name = self.vars["name"].get() or b.name
        b.width, b.height = w, h
        for k, v in vals.items():
            setattr(st, k, v)
        st.classes = classes
        for n in b.nets.values():
            if n.cls not in classes:
                n.cls = next(iter(classes))
        b.touch()
        self.app.set_title()
        self.app.fit()
        self.d.destroy()


# ---------------------------------------------------------------------------------------
class IslandDialog:
    """Ground fill: copper over the whole board as ground, every other net cut free from it."""

    GUESS = "(guess: %s)"

    def __init__(self, app) -> None:
        from .islands import guess_ground
        self.app = app
        b = app.board
        st = b.settings
        d = self.d = tk.Toplevel(app.root)
        d.title("Ground fill (RF / Manhattan)")
        d.transient(app.root)
        top = d
        d = ttk.Frame(top, padding=6)        # a themed frame, so the labels match the window background
        d.pack(fill="both", expand=True)
        pad = {"padx": 8, "pady": 3}
        ttk.Label(d, text="Quick and dirty RF / fast analogue: the board stays copper as one big ground, and "
                          "every other net is cut free from it with a gap. Solder the parts straight onto "
                          "the copper (deadbug / Manhattan style). The ground net is joined by the fill, so "
                          "Auto-route leaves it alone. For pads of your own size and shape, use the Island tool (I).", wraplength=380, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w", **pad)
        self.on = tk.BooleanVar(value=st.island_mode)
        ttk.Checkbutton(d, text="Ground fill over the board", variable=self.on).grid(
            row=1, column=0, columnspan=2, sticky="w", **pad)
        ttk.Label(d, text="Ground net (the fill)").grid(row=2, column=0, sticky="w", **pad)
        g = guess_ground(b) or "none"
        self.guess_text = self.GUESS % g
        names = [self.guess_text] + sorted(b.nets)
        self.net = tk.StringVar(value=st.island_net if st.island_net in b.nets else self.guess_text)
        ttk.Combobox(d, textvariable=self.net, values=names, state="readonly", width=18).grid(row=2, column=1, **pad)
        ttk.Label(d, text="Gap round each island (mm)").grid(row=3, column=0, sticky="w", **pad)
        self.gap = tk.StringVar(value="%g" % st.island_gap)
        ttk.Entry(d, textvariable=self.gap, width=10).grid(row=3, column=1, sticky="w", **pad)
        ttk.Label(d, text="Fatten other nets' copper by up to (mm)").grid(row=4, column=0, sticky="w", **pad)
        self.grow = tk.StringVar(value="%g" % st.island_grow)
        ttk.Entry(d, textvariable=self.grow, width=10).grid(row=4, column=1, sticky="w", **pad)
        n_tht = sum(1 for r, pl in b.parts.items() if (pl.style != "dead" or pl.pad_styles) and not b.is_smd(r))
        self.dead = tk.BooleanVar(value=False)
        ttk.Checkbutton(d, text="Make every pad a deadbug pad (no holes to drill; %d part(s) to change)" % n_tht,
                        variable=self.dead).grid(row=5, column=0, columnspan=2, sticky="w", **pad)
        self.drop = tk.BooleanVar(value=st.island_drop_floating)
        ttk.Checkbutton(d, text="Remove pieces of fill that no ground pin sits on (floating copper)",
                        variable=self.drop).grid(row=6, column=0, columnspan=2, sticky="w", **pad)
        rf = ttk.LabelFrame(d, text="Ground contact (thermal reliefs)", padding=4)
        rf.grid(row=7, column=0, columnspan=2, sticky="we", padx=8, pady=(6, 2))
        self.relief = tk.BooleanVar(value=st.relief)
        ttk.Checkbutton(rf, text="Thermal reliefs: a ring of bare board round each ground pad, bridged by spokes\n"
                                 "(so the iron does not have to heat the whole board)", variable=self.relief,
                        command=self._relief_info).grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Label(rf, text="Spokes").grid(row=1, column=0, sticky="w")
        self.spokes = tk.StringVar(value=str(st.relief_spokes))
        sp = ttk.Spinbox(rf, from_=2, to=8, textvariable=self.spokes, width=4, command=self._relief_info)
        sp.grid(row=1, column=1, sticky="w")
        ttk.Label(rf, text="Spoke width (mm)").grid(row=1, column=2, sticky="w", padx=(8, 0))
        self.swidth = tk.StringVar(value="%g" % st.relief_width)
        ttk.Entry(rf, textvariable=self.swidth, width=6).grid(row=1, column=3, sticky="w")
        ttk.Label(rf, text="Ring width (mm)").grid(row=2, column=0, sticky="w")
        self.sgap = tk.StringVar(value="%g" % st.relief_gap)
        ttk.Entry(rf, textvariable=self.sgap, width=6).grid(row=2, column=1, sticky="w")
        ttk.Label(rf, text="Or size spokes for (A)").grid(row=2, column=2, sticky="w", padx=(8, 0))
        self.amps = tk.StringVar(value="%g" % st.relief_amps if st.relief_amps > 0 else "")
        ae = ttk.Entry(rf, textvariable=self.amps, width=6)
        ae.grid(row=2, column=3, sticky="w")
        self.rislands = tk.BooleanVar(value=st.relief_islands)
        ttk.Checkbutton(rf, text="Relieve copper islands on the ground net too (bigger spokes on big islands)",
                        variable=self.rislands).grid(row=3, column=0, columnspan=4, sticky="w")
        self.rdiag = tk.BooleanVar(value=st.relief_diag)
        ttk.Checkbutton(rf, text="Round pads: spokes at 45 degrees (ovals and rectangles always use their sides)",
                        variable=self.rdiag).grid(row=4, column=0, columnspan=4, sticky="w")
        self.rinfo = tk.StringVar()
        ttk.Label(rf, textvariable=self.rinfo, wraplength=370, justify="left", foreground="#555").grid(
            row=5, column=0, columnspan=4, sticky="w", pady=(2, 0))
        for v in (self.spokes, self.swidth, self.amps):
            v.trace_add("write", lambda *a: self._relief_info())
        self._relief_info()
        ttk.Label(d, text="The gap is never less than the copper-to-copper gap of the board (%g mm). Copper "
                          "is fattened only where it keeps the gap from other nets, ground copper and the edge; "
                          "copper islands you placed keep their size. "
                          "For laser etching keep the gap at least 3 to 4 line intervals." % st.clearance,
                  wraplength=380, justify="left", foreground="#555").grid(row=8, column=0, columnspan=2, sticky="w", **pad)
        bar = ttk.Frame(d)
        bar.grid(row=9, column=0, columnspan=2, pady=8)
        ttk.Button(bar, text="Apply", command=lambda: self.apply(False)).pack(side="left", padx=4)
        ttk.Button(bar, text="OK", command=lambda: self.apply(True)).pack(side="left", padx=4)
        ttk.Button(bar, text="Cancel", command=top.destroy).pack(side="left", padx=4)

    def _relief_values(self):
        n = max(2, min(8, int(float(self.spokes.get() or 4))))
        w = _num(self.swidth, 0.2, 4, "Spoke width")
        g = _num(self.sgap, 0.2, 3, "Ring width")
        a = float(self.amps.get()) if self.amps.get().strip() else 0.0
        if a < 0 or a > 60:
            raise ValueError("Current must be between 0 and 60 A.")
        return n, w, g, a

    def _relief_info(self, *_a) -> None:
        from .islands import relief_current, spoke_width
        from .board import Settings
        try:
            n, w, g, a = self._relief_values()
        except ValueError as exc:
            self.rinfo.set(str(exc))
            return
        st = self.app.board.settings
        tmp = Settings.from_dict(st.to_dict())
        tmp.relief_spokes, tmp.relief_width, tmp.relief_gap, tmp.relief_amps = n, w, g, a
        sw = spoke_width(tmp)
        amps = relief_current(tmp)
        txt = "%d spokes x %.2f mm carry about %.1f A together (IPC-2221, %g oz copper, %g C rise; a guide, and " \
              "conservative for short spokes)." % (n, sw, amps, st.copper_oz, st.temp_rise)
        if a > 0 and sw > w + 1e-9:
            txt = "Sized for %g A: " % a + txt
        if sw >= 2.0:
            txt += " Spokes this wide leave little ring: hand soldering gets harder; above about 3 A per pad the " \
                   "industry simply makes the pad solid (mark the part 'solid' in its panel)."
        self.rinfo.set(txt)

    def apply(self, close: bool) -> None:
        try:
            gap = _num(self.gap, 0.1, 5, "Gap")
            grow = _num(self.grow, 0, 10, "Fatten")
            n, w, g, a = self._relief_values()
        except ValueError as exc:
            messagebox.showerror("SoloTrace", str(exc), parent=self.d)
            return
        net = self.net.get()
        st = self.app.board.settings
        st.island_drop_floating = bool(self.drop.get())
        st.relief, st.relief_spokes, st.relief_width, st.relief_gap, st.relief_amps = bool(self.relief.get()), n, w, g, a
        st.relief_islands, st.relief_diag = bool(self.rislands.get()), bool(self.rdiag.get())
        self.app.set_islands(bool(self.on.get()), "" if net == self.guess_text else net, gap, grow,
                             bool(self.dead.get()))
        self.dead.set(False)
        if close:
            self.d.destroy()


# ---------------------------------------------------------------------------------------
class BackplaneDialog:
    """Back-side ground plane for a double-clad board: vias, clearance rings, stitching."""

    def __init__(self, app) -> None:
        from .islands import guess_ground
        from .plane import fmt_freq, stitch_frequency
        self.app = app
        b = app.board
        st = b.settings
        top = self.d = tk.Toplevel(app.root)
        top.title("Back-side ground plane (double-clad board)")
        top.transient(app.root)
        d = ttk.Frame(top, padding=6)
        d.pack(fill="both", expand=True)
        pad = {"padx": 8, "pady": 3}
        ttk.Label(d, text="For a double-sided copper-clad board: all traces stay on the copper side as usual, and the "
                          "component side is left as one sheet of copper used as ground. Ground leads are soldered on "
                          "both sides; a VIA is a hole with a bit of wire soldered both sides (Via tool, key V); every "
                          "other hole gets a bare ring in the plane so its lead does not touch ground.",
                  wraplength=420, justify="left").grid(row=0, column=0, columnspan=2, sticky="w", **pad)
        self.on = tk.BooleanVar(value=st.backplane)
        ttk.Checkbutton(d, text="Use the back of the board as a ground plane", variable=self.on).grid(
            row=1, column=0, columnspan=2, sticky="w", **pad)
        ttk.Label(d, text="Ground net").grid(row=2, column=0, sticky="w", **pad)
        g = guess_ground(b) or "none"
        self.guess_text = "(guess: %s)" % g
        self.net = tk.StringVar(value=st.island_net if st.island_net in b.nets else self.guess_text)
        ttk.Combobox(d, textvariable=self.net, values=[self.guess_text] + sorted(b.nets), state="readonly",
                     width=18).grid(row=2, column=1, sticky="w", **pad)
        self.vars: Dict[str, tk.StringVar] = {}
        rows = [("backplane_clearance", "Bare ring round each non-ground hole, beyond the hole (mm)", st.backplane_clearance),
                ("via_drill", "Via hole (mm; 0.7 for 0.6 mm wire)", st.via_drill),
                ("via_pad", "Via pad on the trace side (mm)", st.via_pad),
                ("stitch_spacing", "Stitching via grid (mm)", st.stitch_spacing)]
        for i, (k, label, val) in enumerate(rows):
            ttk.Label(d, text=label, wraplength=300, justify="left").grid(row=3 + i, column=0, sticky="w", **pad)
            v = tk.StringVar(value="%g" % val)
            self.vars[k] = v
            ttk.Entry(d, textvariable=v, width=8).grid(row=3 + i, column=1, sticky="w", **pad)
        self.relief = tk.BooleanVar(value=st.backplane_relief)
        ttk.Checkbutton(d, text="Thermal reliefs in the plane round ground leads and vias\n(spoke settings are under "
                                "Ground fill settings)", variable=self.relief).grid(row=7, column=0, columnspan=2,
                                                                                    sticky="w", **pad)
        self.finfo = tk.StringVar()
        ttk.Label(d, textvariable=self.finfo, wraplength=420, justify="left", foreground="#555").grid(
            row=8, column=0, columnspan=2, sticky="w", **pad)

        def upd(*_a) -> None:
            try:
                sp = float(self.vars["stitch_spacing"].get())
            except ValueError:
                self.finfo.set("")
                return
            self.finfo.set("Stitching vias %g mm apart keep the plane and the front ground one mesh up to about %s "
                           "(lambda/20 in FR4). The LC worry: two copper sheets joined at ONE point do resonate, but on "
                           "a 100 mm board that is near 700 MHz; joined at every ground pin plus this grid they are a "
                           "low-impedance mesh, which is how multilayer boards are built."
                           % (sp, fmt_freq(stitch_frequency(sp))))
        self.vars["stitch_spacing"].trace_add("write", upd)
        upd()
        bar = ttk.Frame(d)
        bar.grid(row=9, column=0, columnspan=2, sticky="w", **pad)
        ttk.Button(bar, text="Add stitching vias now", width=0, command=self.stitch).pack(side="left")
        ttk.Button(bar, text="Via at every ground pin without a hole", width=0, command=self.pin_vias).pack(side="left", padx=4)
        ttk.Button(bar, text="Countersink list...", width=0, command=self.countersink).pack(side="left")
        ttk.Label(d, text="No etching on the back at all: leave it solid, drill, and countersink every non-ground "
                          "hole with a 2 to 2.5 mm drill tip (the list above). Or etch / burn the exported top "
                          "copper layer; then front-to-back alignment must be within the ring allowance.",
                  wraplength=420, justify="left", foreground="#555").grid(row=10, column=0, columnspan=2, sticky="w", **pad)
        bar2 = ttk.Frame(d)
        bar2.grid(row=11, column=0, columnspan=2, pady=8)
        ttk.Button(bar2, text="Apply", command=lambda: self.apply(False)).pack(side="left", padx=4)
        ttk.Button(bar2, text="OK", command=lambda: self.apply(True)).pack(side="left", padx=4)
        ttk.Button(bar2, text="Cancel", command=top.destroy).pack(side="left", padx=4)

    def _read(self) -> Optional[dict]:
        try:
            return {"backplane_clearance": _num(self.vars["backplane_clearance"], 0.1, 3, "Ring"),
                    "via_drill": _num(self.vars["via_drill"], 0.3, 3, "Via hole"),
                    "via_pad": _num(self.vars["via_pad"], 1.0, 5, "Via pad"),
                    "stitch_spacing": _num(self.vars["stitch_spacing"], 2, 100, "Stitching grid")}
        except ValueError as exc:
            messagebox.showerror("SoloTrace", str(exc), parent=self.d)
            return None

    def apply(self, close: bool) -> None:
        vals = self._read()
        if vals is None:
            return
        net = self.net.get()
        self.app.set_backplane(bool(self.on.get()), "" if net == self.guess_text else net, vals, bool(self.relief.get()))
        if close:
            self.d.destroy()

    def stitch(self) -> None:
        self.apply(False)
        self.app.add_stitch_vias()

    def pin_vias(self) -> None:
        self.apply(False)
        self.app.add_pin_vias()

    def countersink(self) -> None:
        self.apply(False)
        self.app.show_countersink_list()


class CoilDialog:
    """The PCB coil generator: outer area plus the inductance wanted, or plus the turns wanted."""

    def __init__(self, app) -> None:
        self.app = app
        d = self.d = tk.Toplevel(app.root)
        d.title("PCB coil generator")
        d.transient(app.root)
        f = ttk.Frame(d, padding=10)
        f.pack(fill="both", expand=True)
        self.mode = tk.StringVar(value="uh")
        ttk.Radiobutton(f, text="I know the area and the inductance wanted (find the turns)", value="uh",
                        variable=self.mode, command=self._mode).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Radiobutton(f, text="I know the area and the number of turns (work out the inductance)", value="turns",
                        variable=self.mode, command=self._mode).grid(row=1, column=0, columnspan=2, sticky="w")
        self.v = {}
        self.ent = {}
        rows = (("width", "Outer width (mm)", "30"), ("height", "Outer height (mm)", "20"),
                ("uh", "Inductance wanted (uH)", "1.5"), ("turns", "Turns wanted", "8"),
                ("track", "Track width (mm)", "0.5"), ("gap", "Smallest gap between turns (mm)", "0.4"),
                ("thick", "Copper thickness (um; 35 = 1 oz)", "35"), ("freq", "Frequency (MHz, optional)", ""),
                ("name", "Part name (optional)", ""))
        for i, (k, t, val) in enumerate(rows):
            ttk.Label(f, text=t).grid(row=i + 2, column=0, sticky="w", pady=1)
            self.v[k] = tk.StringVar(value=val)
            e = ttk.Entry(f, textvariable=self.v[k], width=22)
            e.grid(row=i + 2, column=1, pady=1)
            self.ent[k] = e
        self.out = tk.StringVar(value="Press Calculate to see the coil.")
        ttk.Label(f, textvariable=self.out, wraplength=380, justify="left", style="Muted.TLabel").grid(
            row=12, column=0, columnspan=2, sticky="w", pady=8)
        ttk.Label(f, text="A flat rectangular spiral on one copper layer, saved under My parts. The inductance is an "
                          "ESTIMATE for a coil in air: measure the real one. On a single-sided board the inner end needs "
                          "an insulated wire over the turns (pins 2 and 3 of the part are that wire).",
                  wraplength=380, justify="left").grid(row=13, column=0, columnspan=2, sticky="w")
        bf = ttk.Frame(f)
        bf.grid(row=14, column=0, columnspan=2, pady=8)
        ttk.Button(bf, text="Calculate", command=self.calc).pack(side="left", padx=3)
        ttk.Button(bf, text="Save coil and place", command=self.save).pack(side="left", padx=3)
        ttk.Button(bf, text="Close", command=d.destroy).pack(side="left", padx=3)
        self._mode()

    def _mode(self) -> None:
        uh = self.mode.get() == "uh"
        self.ent["uh"].configure(state="normal" if uh else "disabled")
        self.ent["turns"].configure(state="disabled" if uh else "normal")

    def values(self) -> dict:
        v = {k: s.get() for k, s in self.v.items()}
        v["mode"] = self.mode.get()
        return v

    def calc(self) -> Optional["coilmod.CoilResult"]:
        try:
            res = coilmod.design_from_values(self.values())
        except ValueError as exc:
            self.out.set(str(exc))
            return None
        self.out.set(res.summary())
        return res if res.ok else None

    def save(self) -> None:
        res = self.calc()
        if res is None:
            return
        part = coilmod.coil_part(res, name=self.v["name"].get().strip())
        try:
            fn = library.save_user_part(part)
        except Exception as exc:
            messagebox.showerror("SoloTrace", "Could not save the coil:\n%s" % exc, parent=self.d)
            return
        self.app.reload_library()
        self.app.arm_part(part.id)
        self.app.status("Saved %s to %s. It is under My parts and armed: click the board to place it." % (part.name, fn))
        self.d.destroy()


class DatasheetDialog:
    """Part from a datasheet PDF: read the text, guess the package and the pin names, let the user check them."""

    def __init__(self, app, path: Optional[str] = None) -> None:
        self.app = app
        self.res: Optional[dsmod.DatasheetResult] = None
        self.file = ""
        d = self.d = tk.Toplevel(app.root)
        d.title("Part from a datasheet PDF")
        d.transient(app.root)
        f = ttk.Frame(d, padding=10)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        top = ttk.Frame(f)
        top.grid(row=0, column=0, columnspan=2, sticky="we")
        ttk.Button(top, text="Open a datasheet PDF...", command=self.pick).pack(side="left")
        self.file_lbl = ttk.Label(top, text="  No file yet.", style="Muted.TLabel")
        self.file_lbl.pack(side="left")
        self.v = {k: tk.StringVar() for k in ("name", "fp", "labels")}
        ttk.Label(f, text="Part name").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=self.v["name"], width=50).grid(row=1, column=1, sticky="we", pady=2)
        ttk.Label(f, text="Footprint").grid(row=2, column=0, sticky="w", pady=2)
        self.fp = ttk.Combobox(f, textvariable=self.v["fp"], state="readonly", width=70)
        self.fp.grid(row=2, column=1, sticky="we", pady=2)
        self.fp.bind("<<ComboboxSelected>>", lambda e: self.relabel())
        ttk.Label(f, text="Pin labels, pin 1 first\n('.' = none)").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Entry(f, textvariable=self.v["labels"], width=70).grid(row=3, column=1, sticky="we", pady=2)
        self.rep = tk.Text(f, width=80, height=8, wrap="word", relief="flat", bg="#f4f6f8")
        self.rep.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=6)
        f.rowconfigure(4, weight=1)
        ttk.Label(f, text="CHECK the names against the datasheet's drawing before etching: this is a best guess from "
                          "the text of the PDF (pictures, such as a scanned datasheet, cannot be read). Labels longer "
                          "than 6 characters are shortened.", wraplength=560, justify="left").grid(
            row=5, column=0, columnspan=2, sticky="w")
        bf = ttk.Frame(f)
        bf.grid(row=6, column=0, columnspan=2, pady=8)
        ttk.Button(bf, text="Save part and place", command=self.save).pack(side="left", padx=3)
        ttk.Button(bf, text="Close", command=d.destroy).pack(side="left", padx=3)
        self.keys: List[str] = []
        self._show("Pick the PDF datasheet of a part. SoloTrace reads its text, guesses the package from names like "
                   "PDIP-8, TO-220 or TO-126 and reads the pin names from the pin table and the package sketch.")
        if path:
            self.load(path)

    def _show(self, text: str) -> None:
        self.rep.configure(state="normal")
        self.rep.delete("1.0", "end")
        self.rep.insert("1.0", text)
        self.rep.configure(state="disabled")

    def pick(self) -> None:
        p = filedialog.askopenfilename(parent=self.d, filetypes=[("PDF datasheet", "*.pdf"), ("All files", "*")])
        if p:
            self.load(p)

    def load(self, path: str) -> None:
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            messagebox.showerror("SoloTrace", "Could not open the file:\n%s" % exc, parent=self.d)
            return
        self.file = os.path.basename(path)

        def prog(i: int, n: int) -> None:          # a life sign on slow PCs
            self._show("Reading %s: page %d of %d..." % (self.file, i, n))
            self.d.update()
        try:
            self.res = dsmod.analyse(data, self.file, progress=prog)
        except dsmod.PdfError as exc:
            self._show("Could not read %s: %s" % (self.file, exc))
            return
        except Exception as exc:      # noqa: BLE001  a damaged file must never stop the app
            self._show("Could not read %s (%s: %s). Try saving it again as a new PDF from a PDF viewer."
                       % (self.file, type(exc).__name__, exc))
            return
        self.file_lbl.configure(text="  " + self.file)
        choices = self.res.footprint_choices()
        self.keys = [k for k, _ in choices]
        self.fp.configure(values=["%s  -  %s" % (k, t) for k, t in choices])
        self.v["name"].set(self.res.name)
        if self.keys:
            self.fp.current(0)
        self.relabel()

    def key(self) -> str:
        i = self.fp.current()
        return self.keys[i] if 0 <= i < len(self.keys) else ""

    def relabel(self) -> None:
        if self.res is None or not self.key():
            return
        self.v["labels"].set(self.res.labels_text(self.key()))
        fp = dsmod.footprint_for(self.key())
        self._show(self.res.report(self.key()) + ("\n\nFootprint: " + fp.note if fp is not None and fp.note else ""))

    def save(self) -> None:
        if not self.key():
            messagebox.showinfo("SoloTrace", "Open a datasheet PDF first (or pick a footprint).", parent=self.d)
            return
        try:
            part = dsmod.make_part(self.key(), self.v["labels"].get(), self.v["name"].get(), self.file)
            fn = library.save_user_part(part)
        except (ValueError, OSError) as exc:
            messagebox.showerror("SoloTrace", "Could not save the part:\n%s" % exc, parent=self.d)
            return
        self.app.reload_library()
        self.app.arm_part(part.id)
        self.app.status("Saved %s to %s with %d pin labels. It is under My parts and armed: click the board to place it."
                        % (part.name, fn, len(part.labels)))
        self.d.destroy()


class FootprintWizard:
    """Build your own part: type or click pads, or start from a preset or a KiCad file."""

    def __init__(self, app, preset: Optional[PartDef] = None) -> None:
        self.app = app
        d = self.d = tk.Toplevel(app.root)
        d.title("New footprint")
        d.geometry("860x560")
        d.transient(app.root)
        self.pads: List[PadDef] = []
        left = ttk.Frame(d, padding=6)
        left.pack(side="left", fill="y")
        self.v = {k: tk.StringVar() for k in ("name", "category", "prefix", "note", "pad", "drill", "grid")}
        self.v["category"].set("Custom")
        self.v["prefix"].set("U")
        self.v["pad"].set("1.8")
        self.v["drill"].set("0.9")
        self.v["grid"].set("1.27")
        for i, (k, t) in enumerate((("name", "Part name"), ("category", "Category"), ("prefix", "Ref prefix (R, C, U...)"),
                                    ("note", "Note"), ("pad", "New pad size (mm)"), ("drill", "New pad hole (mm)"),
                                    ("grid", "Click grid (mm)"))):
            ttk.Label(left, text=t).grid(row=i, column=0, sticky="w", pady=1)
            if k == "category":
                ttk.Combobox(left, textvariable=self.v[k], values=library.CATEGORIES, width=16).grid(row=i, column=1, pady=1)
            else:
                ttk.Entry(left, textvariable=self.v[k], width=18).grid(row=i, column=1, pady=1)
        pf = ttk.LabelFrame(left, text="Start from a preset", padding=4)
        pf.grid(row=8, column=0, columnspan=2, sticky="we", pady=6)
        self.pre = {k: tk.StringVar(value=val) for k, val in (("n", "8"), ("row", "7.62"), ("cols", "4"), ("rows", "1"), ("pitch", "2.54"))}
        r1 = ttk.Frame(pf)
        r1.pack(anchor="w")
        ttk.Label(r1, text="DIP pins").pack(side="left")
        ttk.Entry(r1, textvariable=self.pre["n"], width=4).pack(side="left")
        ttk.Label(r1, text="row mm").pack(side="left")
        ttk.Entry(r1, textvariable=self.pre["row"], width=6).pack(side="left")
        ttk.Button(r1, text="Make", command=self.preset_dip).pack(side="left", padx=3)
        r2 = ttk.Frame(pf)
        r2.pack(anchor="w", pady=2)
        ttk.Label(r2, text="Header").pack(side="left")
        ttk.Entry(r2, textvariable=self.pre["cols"], width=3).pack(side="left")
        ttk.Label(r2, text="x").pack(side="left")
        ttk.Entry(r2, textvariable=self.pre["rows"], width=3).pack(side="left")
        ttk.Label(r2, text="pitch").pack(side="left")
        ttk.Entry(r2, textvariable=self.pre["pitch"], width=5).pack(side="left")
        ttk.Button(r2, text="Make", command=self.preset_header).pack(side="left", padx=3)
        ttk.Label(left, text="Pads: name x y shape(round|oval|rect) w h drill\n(x, y in mm from pin 1 at 0 0; y up)",
                  justify="left").grid(row=9, column=0, columnspan=2, sticky="w")
        self.txt = tk.Text(left, width=40, height=12, font=("TkFixedFont", 9))
        self.txt.grid(row=10, column=0, columnspan=2)
        bf = ttk.Frame(left)
        bf.grid(row=11, column=0, columnspan=2, pady=6)
        ttk.Button(bf, text="Update preview", command=self.parse).pack(side="left", padx=2)
        ttk.Button(bf, text="Save part", command=self.save).pack(side="left", padx=2)
        right = ttk.Frame(d, padding=6)
        right.pack(side="left", fill="both", expand=True)
        ttk.Label(right, text="Click to add a pad. Right-click a pad to remove it. Pin 1 is at the cross.",
                  wraplength=420).pack(anchor="w")
        self.cv = tk.Canvas(right, bg="#16301c", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Button-1>", self.add_click)
        self.cv.bind("<Button-3>", self.del_click)
        self.cv.bind("<Button-2>", self.del_click)
        self.cv.bind("<Configure>", lambda e: self.draw())
        self.s = 12.0
        self.ox = 60.0
        self.oy = 60.0
        if preset:
            self.v["name"].set(preset.name)
            self.v["category"].set(preset.category)
            self.v["prefix"].set(preset.prefix)
            self.v["note"].set(preset.note)
            self.pads = list(preset.pads)
        else:
            self.pads = [PadDef("1", 0.0, 0.0, "round", 1.8, 1.8, 0.9), PadDef("2", 2.54, 0.0, "round", 1.8, 1.8, 0.9)]
        self.sync_text()
        self.draw()

    def sync_text(self) -> None:
        self.txt.delete("1.0", "end")
        for p in self.pads:
            self.txt.insert("end", "%s %g %g %s %g %g %g\n" % (p.name, p.x, p.y, p.shape, p.w, p.h, p.drill))

    def parse(self) -> bool:
        pads: List[PadDef] = []
        for n, line in enumerate(self.txt.get("1.0", "end").splitlines(), 1):
            if not line.strip():
                continue
            t = line.split()
            try:
                if len(t) < 3:
                    raise ValueError("needs at least: name x y")
                shape = t[3] if len(t) > 3 else "round"
                if shape not in ("round", "oval", "rect"):
                    raise ValueError("shape must be round, oval or rect")
                w = float(t[4]) if len(t) > 4 else 1.8
                h = float(t[5]) if len(t) > 5 else w
                dr = float(t[6]) if len(t) > 6 else 0.9
                if w <= 0 or h <= 0 or dr < 0 or dr >= min(w, h):
                    raise ValueError("pad size must be bigger than the hole")
                pads.append(PadDef(t[0], float(t[1]), float(t[2]), shape, w, h, dr))
            except ValueError as exc:
                messagebox.showerror("SoloTrace", "Line %d: %s" % (n, exc), parent=self.d)
                return False
        names = [p.name for p in pads]
        if len(set(names)) != len(names):
            messagebox.showerror("SoloTrace", "Pad names must be different.", parent=self.d)
            return False
        self.pads = pads
        self.draw()
        return True

    def preset_dip(self) -> None:
        try:
            n = int(self.pre["n"].get())
            row = float(self.pre["row"].get())
            if n < 4 or n % 2 or n > 64:
                raise ValueError
        except ValueError:
            messagebox.showerror("SoloTrace", "DIP pins must be an even number from 4 to 64.", parent=self.d)
            return
        self.pads = list(library.dip(n, row).pads)
        self.v["prefix"].set("U")
        self.v["name"].set("DIP-%d (%.2f mm rows)" % (n, row))
        self.sync_text()
        self.draw()

    def preset_header(self) -> None:
        try:
            c, r, pitch = int(self.pre["cols"].get()), int(self.pre["rows"].get()), float(self.pre["pitch"].get())
            if not (1 <= c <= 40 and 1 <= r <= 4):
                raise ValueError
        except ValueError:
            messagebox.showerror("SoloTrace", "Use 1 to 40 columns and 1 to 4 rows.", parent=self.d)
            return
        self.pads = list(library.header(c, r, pitch).pads)
        self.v["prefix"].set("J")
        self.v["name"].set("Header %dx%d, %.2f mm" % (c, r, pitch))
        self.sync_text()
        self.draw()

    def _fit(self) -> None:
        w = max(100, self.cv.winfo_width())
        h = max(100, self.cv.winfo_height())
        if not self.pads:
            self.s, self.ox, self.oy = 12.0, 60.0, h - 60.0
            return
        xs = [p.x for p in self.pads]
        ys = [p.y for p in self.pads]
        x0, x1 = min(xs) - 3, max(xs) + 3
        y0, y1 = min(ys) - 3, max(ys) + 3
        self.s = max(3.0, min((w - 20) / (x1 - x0), (h - 20) / (y1 - y0), 40.0))
        self.ox = 10 - x0 * self.s
        self.oy = h - 10 + y0 * self.s

    def draw(self) -> None:
        c = self.cv
        c.delete("all")
        self._fit()
        s = self.s
        for p in self.pads:
            x, y = self.ox + p.x * s, self.oy - p.y * s
            if p.shape == "rect":
                c.create_rectangle(x - p.w * s / 2, y - p.h * s / 2, x + p.w * s / 2, y + p.h * s / 2, fill="#d79a4e", outline="")
            elif p.shape == "oval":
                c.create_oval(x - p.w * s / 2, y - p.h * s / 2, x + p.w * s / 2, y + p.h * s / 2, fill="#d79a4e", outline="")
            else:
                r = p.w * s / 2
                c.create_oval(x - r, y - r, x + r, y + r, fill="#d79a4e", outline="")
            r = p.drill * s / 2
            c.create_oval(x - r, y - r, x + r, y + r, fill="#16301c", outline="")
            c.create_text(x, y - p.h * s / 2 - 7, text=p.name, fill="white", font=("TkDefaultFont", 8))
        x, y = self.ox, self.oy
        c.create_line(x - 8, y, x + 8, y, fill="#fff")
        c.create_line(x, y - 8, x, y + 8, fill="#fff")

    def _pt(self, e):
        try:
            g = max(0.1, float(self.v["grid"].get()))
        except ValueError:
            g = 1.27
        x = (e.x - self.ox) / self.s
        y = (self.oy - e.y) / self.s
        return (round(x / g) * g, round(y / g) * g)

    def add_click(self, e) -> None:
        x, y = self._pt(e)
        try:
            w = float(self.v["pad"].get())
            dr = float(self.v["drill"].get())
        except ValueError:
            return
        names = {p.name for p in self.pads}
        n = 1
        while str(n) in names:
            n += 1
        self.pads.append(PadDef(str(n), x, y, "round", w, w, dr))
        self.sync_text()
        self.draw()

    def del_click(self, e) -> None:
        x = (e.x - self.ox) / self.s
        y = (self.oy - e.y) / self.s
        if not self.pads:
            return
        best = min(self.pads, key=lambda p: (p.x - x) ** 2 + (p.y - y) ** 2)
        if (best.x - x) ** 2 + (best.y - y) ** 2 < 4.0:
            self.pads.remove(best)
            self.sync_text()
            self.draw()

    def save(self) -> None:
        if not self.parse():
            return
        name = self.v["name"].get().strip()
        if not name or not self.pads:
            messagebox.showerror("SoloTrace", "Give the part a name and at least one pad.", parent=self.d)
            return
        # pads must be at least a clearance apart
        for i, a in enumerate(self.pads):
            for b in self.pads[i + 1:]:
                gap = ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5 - (max(a.w, a.h) + max(b.w, b.h)) / 2
                if gap < 0.25:
                    if not messagebox.askyesno("SoloTrace", "Pads %s and %s are closer than 0.25 mm. Save anyway?" % (a.name, b.name), parent=self.d):
                        return
                    break
        xs = [p.x for p in self.pads]
        ys = [p.y for p in self.pads]
        m = max(max(p.w, p.h) for p in self.pads) / 2 + 0.6
        x0, x1, y0, y1 = min(xs) - m, max(xs) + m, min(ys) - m, max(ys) + m
        pid = "USR_" + re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")
        part = PartDef(pid, name, self.v["category"].get() or "Custom", (self.v["prefix"].get() or "U")[:3],
                       self.pads, [("rect", x0, y0, x1, y1)], (x0, y0, x1, y1), "part", (0.0, -1.0), self.v["note"].get())
        try:
            path = library.save_user_part(part)
        except Exception as exc:
            messagebox.showerror("SoloTrace", "Could not save:\n%s" % exc, parent=self.d)
            return
        self.app.reload_library()
        self.app.status("Saved your part '%s' to %s" % (name, path))
        self.d.destroy()


# ---------------------------------------------------------------------------------------
def make_preview(board: Board, job, maxw: int = 560, maxh: int = 400) -> tk.PhotoImage:
    """Raster picture of what the laser will burn (orange) and what stays painted (dark)."""
    s = min(maxw / board.width, maxh / board.height)
    w, h = max(1, int(board.width * s)), max(1, int(board.height * s))
    img = tk.PhotoImage(width=w, height=h)
    paint, burn = "#1c2a20", "#ff9a1f"
    rows: Dict[float, list] = {}
    for x0, y, x1, _y in job.segments:
        rows.setdefault(round(y, 5), []).append((x0, x1))
    ys = sorted(rows)
    blank = "{" + " ".join([paint] * w) + "}"
    tol = max(1.0 / s, 0.1)
    for py in range(h):
        y = board.height - (py + 0.5) / s
        if not ys:
            img.put(blank, to=(0, py))
            continue
        k = bisect.bisect_left(ys, y)
        cand = [ys[i] for i in (k - 1, k) if 0 <= i < len(ys)]
        near = min(cand, key=lambda v: abs(v - y))
        if abs(near - y) > tol:
            img.put(blank, to=(0, py))
            continue
        row = [paint] * w
        for a, c in rows[near]:
            for px in range(max(0, int(a * s)), min(w, int(c * s) + 1)):
                row[px] = burn
        img.put("{" + " ".join(row) + "}", to=(0, py))
    return img


class LaserDialog:
    def __init__(self, app) -> None:
        self.app = app
        self.board = app.board
        d = self.d = tk.Toplevel(app.root)
        d.title("Laser export - Elegoo Phecda (GRBL-style, untested on a real machine)")
        d.geometry("1040x700")
        d.transient(app.root)
        cfg = {}
        try:
            from .app import load_config
            cfg = load_config().get("laser", {})
        except Exception:
            pass
        self.o = LaserOptions.from_dict(cfg)
        self.v: Dict[str, tk.Variable] = {}
        self.job = None
        left = ttk.Frame(d, padding=6)
        left.pack(side="left", fill="y")
        warn = tk.Label(left, text="WORK IN PROGRESS. The laser only removes PAINT (paint the copper, burn, then etch).\n"
                        "Wear laser eye protection and ventilate. Run the test cards before a real board.",
                        bg="#b8860b", fg="white", justify="left", wraplength=330, padx=4, pady=3)
        warn.pack(fill="x")
        self.v["layer"] = tk.StringVar(value="bottom")
        if self.board.settings.backplane:
            lf = ttk.LabelFrame(left, text="Which side", padding=4)
            lf.pack(fill="x", pady=4)
            ttk.Radiobutton(lf, text="Copper side (traces)", value="bottom", variable=self.v["layer"],
                            command=self.refresh).pack(anchor="w")
            ttk.Radiobutton(lf, text="Back-side ground plane (component side; burns only the clearance rings "
                                     "and reliefs; not mirrored)", value="top", variable=self.v["layer"],
                            command=self.refresh).pack(anchor="w")
        mf = ttk.LabelFrame(left, text="What to burn", padding=4)
        mf.pack(fill="x", pady=4)
        self.v["mode"] = tk.StringVar(value=self.o.mode)
        for val, text in (("negative", "Negative: burn everything except the copper (cleanest etch, slowest)"),
                          ("isolation", "Isolation: burn only a gap around the copper (fast)"),
                          ("positive", "Positive: burn the copper shapes themselves")):
            ttk.Radiobutton(mf, text=text, value=val, variable=self.v["mode"], command=self.refresh).pack(anchor="w")
        grid = ttk.Frame(left)
        grid.pack(fill="x")
        fields = [("trace_comp", "Trace adjust (mm per side, + fatter, - thinner / wider gaps)"),
                  ("gap", "Isolation gap width (mm)"), ("border", "Unburned border at board edge (mm)"),
                  ("line_interval", "Line spacing (mm; spot is about 0.07 x 0.13)"), ("feed", "Speed (mm/min)"),
                  ("power", "Power (% of S max)"), ("smax", "S max ($30 in GRBL)"), ("passes", "Passes"),
                  ("overscan", "Run-in/out in M3 mode (mm)"), ("dot_dia", "Drill dot diameter (mm)")]
        for i, (k, t) in enumerate(fields):
            ttk.Label(grid, text=t, wraplength=240, justify="left").grid(row=i, column=0, sticky="w", pady=1)
            var = tk.StringVar(value=("%g" % getattr(self.o, k)))
            self.v[k] = var
            ttk.Entry(grid, textvariable=var, width=8).grid(row=i, column=1, padx=4)
        checks = [("mirror", "Mirror for the copper side (normal: leave ticked)"),
                  ("crosshatch", "Cross-hatch (second pass at 90 degrees)"),
                  ("bidirectional", "Burn in both directions"),
                  ("dynamic", "Use M4 dynamic power (untick for M3)"),
                  ("drill_dots", "Mark drill centres")]
        for k, t in checks:
            var = tk.BooleanVar(value=getattr(self.o, k))
            self.v[k] = var
            ttk.Checkbutton(left, text=t, variable=var).pack(anchor="w")
        bf = ttk.Frame(left)
        bf.pack(fill="x", pady=6)
        ttk.Button(bf, text="Update preview", command=self.refresh).pack(side="left")
        ttk.Button(bf, text="Save G-code...", command=self.save_gcode).pack(side="left", padx=4)
        bf2 = ttk.Frame(left)
        bf2.pack(fill="x")
        ttk.Button(bf2, text="Frame file...", command=self.save_frame).pack(side="left")
        ttk.Button(bf2, text="Speed/power test...", command=lambda: self.save_card("speed")).pack(side="left", padx=4)
        ttk.Button(bf2, text="Trace/gap test...", command=lambda: self.save_card("ladder")).pack(side="left")
        right = ttk.Frame(d, padding=6)
        right.pack(side="left", fill="both", expand=True)
        self.summary = tk.StringVar()
        ttk.Label(right, textvariable=self.summary, font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.warn_lbl = tk.Label(right, text="", fg="#b00000", justify="left", wraplength=560)
        self.warn_lbl.pack(anchor="w")
        self.img_lbl = ttk.Label(right)
        self.img_lbl.pack(anchor="nw", pady=4)
        ttk.Label(right, text="Preview: component-side view. Orange = paint burned off, dark = paint stays.",
                  foreground="#555").pack(anchor="w")
        info = ("Setup: jog the laser to the lower-left corner of the board as you look at the COPPER side and set "
                "work zero there (the manual only mentions setting an origin, not homing, so no homing command is sent). Board limit 400 x 400 mm. "
                "G-code assumes GRBL: $32=1 and $30 = S max. Open it in LaserGRBL or LightBurn. "
                "Spot size, speed and power are starting points only: burn the two test cards on scrap first.")
        ttk.Label(right, text=info, wraplength=520, justify="left").pack(anchor="w", pady=6)
        self.img = None
        d.after(80, self.refresh)

    def read(self) -> Optional[LaserOptions]:
        o = LaserOptions()
        try:
            o.mode = self.v["mode"].get()
            for k in ("trace_comp", "gap", "border", "line_interval", "feed", "power", "smax", "overscan", "dot_dia"):
                setattr(o, k, float(self.v[k].get()))
            o.passes = max(1, int(float(self.v["passes"].get())))
            for k in ("mirror", "crosshatch", "bidirectional", "dynamic", "drill_dots"):
                setattr(o, k, bool(self.v[k].get()))
        except ValueError:
            messagebox.showerror("SoloTrace", "One of the numbers is not a number.", parent=self.d)
            return None
        return o

    def refresh(self) -> None:
        o = self.read()
        if o is None:
            return
        try:
            if o.line_interval < 0.01:
                raise ValueError("Line spacing must be at least 0.01 mm.")
            self.job = generate(self.board, o, self.board.name, layer=self.v["layer"].get())
        except Exception as exc:
            messagebox.showerror("SoloTrace", str(exc), parent=self.d)
            return
        self.o = o
        self.summary.set(self.job.summary())
        self.warn_lbl.config(text="\n".join(self.job.warnings))
        self.img = make_preview(self.board, self.job)
        self.img_lbl.config(image=self.img)
        try:
            from .app import load_config, save_config
            c = load_config()
            c["laser"] = o.to_dict()
            save_config(c)
        except Exception:
            pass

    def _name(self, suffix: str) -> str:
        return "%s_%s" % (self.board.name.replace(" ", "_"), suffix)

    def save_gcode(self) -> None:
        o = self.read()
        if o is None:
            return
        self.refresh()
        if self.job is None:
            return
        if any("larger than" in w for w in self.job.warnings):
            messagebox.showerror("SoloTrace", "The board does not fit the Phecda work area.", parent=self.d)
            return
        p = filedialog.asksaveasfilename(parent=self.d, defaultextension=".gcode",
                                         initialfile=self._name("laser-back-plane.gcode" if self.v["layer"].get() == "top"
                                                                else "laser.gcode"),
                                         filetypes=[("G-code", "*.gcode *.nc"), ("All files", "*")])
        if p:
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self.job.gcode)
            self.app.status("Wrote %s (%s)" % (p, self.job.summary()))

    def save_frame(self) -> None:
        o = self.read()
        if o is None:
            return
        p = filedialog.asksaveasfilename(parent=self.d, defaultextension=".gcode", initialfile=self._name("frame.gcode"))
        if p:
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(frame_gcode(self.board, o))
            self.app.status("Wrote frame outline %s" % p)

    def save_card(self, kind: str) -> None:
        o = self.read()
        if o is None:
            return
        job = speed_power_card(o) if kind == "speed" else trace_ladder_card(o)
        p = filedialog.asksaveasfilename(parent=self.d, defaultextension=".gcode",
                                         initialfile="solotrace_%s_test.gcode" % kind)
        if p:
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(job.gcode)
            self.app.status("Wrote test card %s (%s)" % (p, job.summary()))
