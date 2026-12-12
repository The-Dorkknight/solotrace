# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""3D-printed etch resist (VERY EXPERIMENTAL, WILL PROBABLY DAMAGE YOUR PRINTER).

Instead of painting the copper and burning the paint off with a laser, a filament 3D printer
lays one layer of plastic over the copper you want to keep. The board is then etched as usual
and the plastic taken off afterwards.

WHY THIS IS DANGEROUS
    The printer's bed is not where the print starts: the copper-clad board is sitting on it, so
    the nozzle has to stop ``board thickness + layer height`` above the bed, not one layer height.
    Get the board thickness or the Z offset wrong (a thicker board than you typed, a board that is
    not flat, tape or a sheet under it, a bed level done on the bare bed, a printer that "homes"
    Z by pushing the nozzle onto the bed or a probe that sits where the board is) and the nozzle
    is driven into the copper board. That can bend or break the nozzle, strip the hot end, gouge
    or crack the bed (glass, PEI, spring steel) and bend the gantry. Nothing here knows your
    printer. Check the numbers by hand, jog the nozzle down to a sheet of paper on the real
    board and set the Z offset from that, before you press go, and stay next to the stop button.

HOW THE G-CODE IS MADE
    The copper shapes (the same exact geometry the laser export uses, ground fill included) are
    filled with straight lines along X at a pitch a little narrower than the extrusion width, so
    neighbours overlap and fuse. A small round gap is left at each hole centre so the drill has
    something to find. Nothing else is printed: no skirt, no brim, no perimeters, no supports.
    Each run is printed, the filament retracted, the nozzle lifted, and moved to the next run.
    Extrusion is relative (M83); the amount per millimetre is layer height x line width divided by
    the filament cross-section, times the flow factor.

WHAT IS NOT KNOWN (nothing here has been run on a real printer or etched)
    Whether a 0.2 mm plastic layer survives the etchant long enough, how clean the edges are with
    a 0.4 mm nozzle (the finest trace/gap is limited by the line width, so expect to design with
    0.8 mm or wider traces and gaps), whether PLA, PETG or ABS sticks best to bare copper, how to
    take the plastic off afterwards without harming the copper (scraping, heat or a solvent for
    that plastic), and the effect of the hot bed on the board. Treat every default as a guess.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple

from . import __version__
from .board import Board
from .geom import merge_intervals, subtract_intervals
from .laser import LaserOptions, _scan, _mirror_lines, _fmt


class PrintResistError(ValueError):
    pass


@dataclass
class PrintResistOptions:
    acknowledge: bool = False          # the user has read the danger notice (nothing is made without it)
    board_thickness: float = 1.6       # mm: the copper-clad board, as measured with calipers
    z_offset: float = 0.0              # mm added to the first-layer height; negative squashes the line
    layer_height: float = 0.2          # mm of plastic over the copper
    nozzle: float = 0.4                # mm
    line_width: float = 0.45           # mm extrusion width
    overlap: float = 0.10              # neighbouring lines overlap by this fraction of the width
    filament_dia: float = 1.75         # mm
    flow: float = 1.0                  # extrusion multiplier
    hotend: float = 205.0              # deg C (PLA guess)
    bed: float = 60.0                  # deg C; 0 leaves the bed off
    feed: float = 1200.0               # mm/min while printing (20 mm/s: slow, it is a single thin layer)
    travel: float = 6000.0             # mm/min
    z_speed: float = 600.0             # mm/min for every Z move
    retract: float = 0.8               # mm
    retract_speed: float = 2400.0      # mm/min
    z_hop: float = 0.4                 # mm lift for every travel
    z_safe: float = 10.0               # mm above the print height for the first and last moves
    prime: float = 2.0                 # mm pushed out in the air before the first line
    origin_x: float = 10.0             # where the board's lower-left corner sits on the bed, mm
    origin_y: float = 10.0
    bed_x: float = 220.0               # bed size, mm
    bed_y: float = 220.0
    mirror: bool = True                # the copper side faces up: mirror the design view in X
    trace_comp: float = 0.0            # mm per side; + fatter, - thinner (the etchant undercuts a little)
    hole_dia: float = 0.6              # mm left unprinted at every hole centre; 0 = print over the holes
    home: bool = True                  # start with G28 (home all axes)
    min_segment: float = 0.15          # shorter runs are dropped, mm
    max_lines: int = 3000

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "PrintResistOptions":
        o = PrintResistOptions()
        for k, v in d.items():
            if hasattr(o, k):
                try:
                    setattr(o, k, type(getattr(o, k))(v))
                except (TypeError, ValueError):
                    pass
        return o

    @property
    def pitch(self) -> float:
        return self.line_width * (1.0 - self.overlap)

    @property
    def z_print(self) -> float:
        return self.board_thickness + self.layer_height + self.z_offset

    @property
    def e_per_mm(self) -> float:
        area = math.pi * (self.filament_dia / 2.0) ** 2
        return self.layer_height * self.line_width * self.flow / area


@dataclass
class ResistJob:
    gcode: str = ""
    segments: List[Tuple[float, float, float, float]] = field(default_factory=list)   # design coords, preview
    print_length: float = 0.0
    filament: float = 0.0
    lines: int = 0
    seconds: float = 0.0
    warnings: List[str] = field(default_factory=list)

    def summary(self) -> str:
        m = int(self.seconds // 60)
        return "%d lines, %.0f mm of plastic, %.0f mm of filament, about %d min %02d s" % (
            self.lines, self.print_length, self.filament, m, int(self.seconds % 60))


DANGER = ("VERY EXPERIMENTAL. This will almost certainly damage your print head and bed unless you know exactly "
          "what you are doing with the Z height offset: the board sits on the bed, so the nozzle must stop "
          "board thickness + layer height above the bed. A wrong number drives the nozzle into the copper board.")


def validate(board: Board, o: PrintResistOptions) -> List[str]:
    """Problems that stop the job. An empty list means it may be made."""
    p: List[str] = []
    if not o.acknowledge:
        p.append("Tick the box to say you have read the danger notice. Nothing is made until you do.")
    for k, lo, hi in (("board_thickness", 0.4, 6.0), ("layer_height", 0.05, 0.6), ("nozzle", 0.1, 1.2),
                      ("line_width", 0.1, 2.0), ("filament_dia", 1.0, 3.2), ("flow", 0.3, 1.5),
                      ("hotend", 120.0, 300.0), ("bed", 0.0, 120.0), ("feed", 100.0, 6000.0),
                      ("travel", 500.0, 20000.0), ("z_speed", 60.0, 3000.0), ("retract", 0.0, 6.0),
                      ("z_hop", 0.0, 5.0), ("z_safe", 2.0, 60.0), ("prime", 0.0, 20.0),
                      ("overlap", 0.0, 0.5), ("hole_dia", 0.0, 3.0), ("trace_comp", -0.5, 0.5)):
        v = getattr(o, k)
        if not (lo <= v <= hi):
            p.append("%s = %g is outside the sane range %g to %g." % (k, v, lo, hi))
    if p:
        return p
    if o.layer_height > o.nozzle * 0.8:
        p.append("Layer height %.2f mm is more than 80%% of the %.2f mm nozzle." % (o.layer_height, o.nozzle))
    if o.line_width < o.nozzle * 0.9 or o.line_width > o.nozzle * 2.0:
        p.append("Line width %.2f mm does not suit a %.2f mm nozzle (use 0.9x to 2x the nozzle)." % (o.line_width, o.nozzle))
    if o.z_print < o.board_thickness + 0.05:
        p.append("The nozzle would stop at Z %.2f mm, which is less than 0.05 mm above the board's top face "
                 "(%.2f mm). That is a crash. Raise the Z offset (it may squash the line by at most "
                 "%.2f mm)." % (o.z_print, o.board_thickness, o.layer_height - 0.05))
    W, H = board.width, board.height
    if o.origin_x < 0 or o.origin_y < 0 or o.origin_x + W > o.bed_x or o.origin_y + H > o.bed_y:
        p.append("A %.0f x %.0f mm board at X %.0f, Y %.0f does not fit a %.0f x %.0f mm bed." % (
            W, H, o.origin_x, o.origin_y, o.bed_x, o.bed_y))
    if int(H / o.pitch) > o.max_lines:
        p.append("More than %d lines: raise the line width or use a smaller board." % o.max_lines)
    return p


def _copper_shapes(board: Board):
    shapes = board.copper()
    from .islands import plan as island_plan
    ip = island_plan(board, full=True)
    fill = None
    if ip is not None:
        shapes = list(shapes) + list(ip.fat)
        fill = (ip.rect, ip.cut)
    return shapes, fill


def _lines(board: Board, o: PrintResistOptions):
    shapes, fill = _copper_shapes(board)
    lo = LaserOptions(mode="positive", trace_comp=o.trace_comp, line_interval=o.pitch, border=0.0,
                      min_segment=o.min_segment, join_gap=0.0, drill_dots=False)
    rows = _scan(shapes, board.width, board.height, lo, [], fill)
    if o.hole_dia > 0:
        r = o.hole_dia / 2.0
        holes = [(x, y) for x, y, _d in board.drills()]
        out = []
        for y, ivs in rows:
            cut = []
            for cx, cy in holes:
                if abs(y - cy) < r:
                    h = math.sqrt(r * r - (y - cy) ** 2)
                    cut.append((cx - h, cx + h))
            if cut:
                ivs = subtract_intervals(ivs, merge_intervals(cut))
                ivs = [(a, c) for a, c in ivs if c - a >= o.min_segment]
            if ivs:
                out.append((y, ivs))
        rows = out
    return rows


def generate(board: Board, o: Optional[PrintResistOptions] = None, title: Optional[str] = None) -> ResistJob:
    """G-code that prints the resist. Raises PrintResistError for any problem (see validate)."""
    o = o or PrintResistOptions()
    probs = validate(board, o)
    if probs:
        raise PrintResistError("\n".join(probs))
    W = board.width
    rows = _lines(board, o)
    job = ResistJob()
    for y, ivs in rows:
        for a, c in ivs:
            job.segments.append((a, y, c, y))
    drawn = _mirror_lines(rows, W) if o.mirror else rows
    zp = o.z_print
    zh = zp + o.z_hop
    zs = zp + o.z_safe
    ox, oy = o.origin_x, o.origin_y
    epm = o.e_per_mm
    c: List[str] = []
    c += [
        "; ==================================================================================",
        "; SoloTrace %s - 3D-PRINTED ETCH RESIST - VERY EXPERIMENTAL" % __version__,
        "; THIS WILL ALMOST CERTAINLY KILL YOUR PRINT HEAD AND BED UNLESS YOU KNOW EXACTLY WHAT",
        "; YOU ARE DOING WITH THE Z HEIGHT OFFSET.",
        "; The copper-clad board sits on the bed, so the nozzle prints at Z = board thickness +",
        "; layer height + Z offset = %.3f + %.3f + %.3f = %.3f mm." % (o.board_thickness, o.layer_height, o.z_offset, zp),
        "; If the real board is thicker than %.2f mm, or not flat, or the printer's Z zero is not the" % o.board_thickness,
        "; bare bed surface, the nozzle goes into the board. Check this on the real machine BEFORE",
        "; starting: jog the nozzle to Z %.2f mm over the board by hand and slide a sheet of paper" % zp,
        "; under it; it should just drag. Stay beside the stop button for the first line.",
        "; Never run this unattended. Nothing here has been run on a real printer.",
        "; ==================================================================================",
        "; Board: %s, %.1f x %.1f mm, lower-left corner at X%.1f Y%.1f on the bed%s." % (
            title or board.name, board.width, board.height, ox, oy,
            ", copper side up, design mirrored in X" if o.mirror else ", NOT mirrored"),
        "; Line width %.2f mm, pitch %.3f mm, layer %.2f mm, nozzle %.2f mm, flow %.2f, %.4f mm of E per mm." % (
            o.line_width, o.pitch, o.layer_height, o.nozzle, o.flow, epm),
        "; Z hop %.2f mm, retract %.2f mm, holes left open %.2f mm." % (o.z_hop, o.retract, o.hole_dia),
    ]
    if o.bed > 0:
        c.append("M140 S%d ; bed" % o.bed)
    c.append("M104 S%d ; hot end (heating, not waiting yet)" % o.hotend)
    if o.home:
        c.append("G28 ; home all axes - CHECK your printer's homing cannot press the nozzle onto the board")
    c += ["G90 ; absolute moves", "M83 ; relative extrusion"]
    if o.bed > 0:
        c.append("M190 S%d ; wait for the bed" % o.bed)
    c += ["M109 S%d ; wait for the hot end" % o.hotend,
          "G92 E0",
          "G1 Z%s F%d ; to the safe height (%.1f mm above the print height), still moving in Z only" % (
              _fmt(zs), o.z_speed, o.z_safe),
          "G0 X%s Y%s F%d ; to the board's lower-left corner, high above it" % (_fmt(ox), _fmt(oy), o.travel)]
    if o.prime > 0:
        c.append("G1 E%s F300 ; prime the nozzle in the air" % _fmt(o.prime))
        c.append("G1 E-%s F%d" % (_fmt(o.retract), o.retract_speed))
    printed = 0.0
    travel_len = 0.0
    nlines = 0
    px, py = ox, oy
    first = True
    c.append("; --- %d rows" % len(drawn))
    for n, (y, ivs) in enumerate(drawn):
        ivs = sorted(ivs)
        if n % 2 == 1:
            ivs = [(b, a) for a, b in reversed(ivs)]
        nlines += 1
        for a, b in ivs:
            ax, ay, bx, by = ox + a, oy + y, ox + b, oy + y
            travel_len += math.hypot(ax - px, ay - py)
            c.append("G0 X%s Y%s F%d" % (_fmt(ax), _fmt(ay), o.travel))
            if first:
                c.append("G1 Z%s F%d ; down to the print height - this is the move that crashes if Z is wrong" % (
                    _fmt(zp), o.z_speed))
                first = False
            else:
                c.append("G1 Z%s F%d" % (_fmt(zp), o.z_speed))
            if o.retract > 0:
                c.append("G1 E%s F%d" % (_fmt(o.retract), o.retract_speed))
            length = abs(b - a)
            c.append("G1 X%s Y%s E%s F%d" % (_fmt(bx), _fmt(by), _fmt(length * epm), o.feed))
            if o.retract > 0:
                c.append("G1 E-%s F%d" % (_fmt(o.retract), o.retract_speed))
            c.append("G1 Z%s F%d" % (_fmt(zh), o.z_speed))
            printed += length
            px, py = bx, by
    c += ["G1 Z%s F%d ; lift well clear of the board" % (_fmt(zs), o.z_speed),
          "G0 X%s Y%s F%d" % (_fmt(ox), _fmt(oy), o.travel),
          "M104 S0", "M140 S0", "M84 ; motors off - the head may be hot and over the board: do not touch",
          "; end of job"]
    job.gcode = "\n".join(c) + "\n"
    job.print_length = printed
    job.filament = printed * epm
    job.lines = nlines
    zmoves = sum(1 for ln in c if ln.startswith("G1 Z"))
    job.seconds = printed / (o.feed / 60.0) + travel_len / (o.travel / 60.0) + zmoves * (o.z_hop / (o.z_speed / 60.0)) + \
        zmoves * 0.05
    job.warnings = [DANGER]
    return job
