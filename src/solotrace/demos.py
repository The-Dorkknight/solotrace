# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Small example boards used by the tests, the screenshots and File > Open example."""
from __future__ import annotations

import random
from typing import Callable, Dict

from .board import Board


def _net(b: Board, name: str, *pins: str, cls: str = "Signal") -> None:
    for p in pins[1:]:
        b.connect(pins[0], p, name)
    b.set_net_class(name, cls)


def flasher_555() -> Board:
    """NE555 astable LED flasher on a 9 V supply (pin numbers as for the standard DIP-8 555)."""
    b = Board(70, 50, "555 LED flasher")
    b.add_part("DIP8_N", 25.4, 38.1, ref="U1", value="NE555")
    b.add_part("TERM_5.08_2", 5.08, 40.64, rot=90, ref="J1", value="9V")
    b.add_part("R_0.25W_10.16", 10.16, 8.89, ref="R1", value="1k")
    b.add_part("R_0.25W_10.16", 25.4, 8.89, ref="R2", value="47k")
    b.add_part("R_0.25W_10.16", 45.72, 8.89, ref="R3", value="470")
    b.add_part("C_ELEC_5", 12.7, 22.86, ref="C1", value="10u")
    b.add_part("C_DISC_5.08", 40.64, 22.86, ref="C2", value="10n")
    b.add_part("LED5", 55.88, 22.86, rot=90, ref="D1", value="LED")
    _net(b, "VCC", "J1.1", "U1.8", "U1.4", "R1.1", cls="Power")
    _net(b, "GND", "J1.2", "U1.1", "C1.2", "C2.2", "D1.1", cls="Power")
    _net(b, "DIS", "R1.2", "R2.1", "U1.7")
    _net(b, "THR", "R2.2", "U1.6", "U1.2", "C1.1")
    _net(b, "CV", "U1.5", "C2.1")
    _net(b, "OUT", "U1.3", "R3.1")
    _net(b, "LEDA", "R3.2", "D1.2")
    return b


def sketch_555() -> Board:
    """The 555 flasher DRAWN as a schematic, with every part still waiting beside the board: use
    "Place and route from sketch" to get the board. The connections come only from the wires and labels."""
    from . import library, schematic as sc
    b = Board(70, 50, "555 LED flasher (sketch)")

    def part(pid, x, y, value, rot=0, mirror=False, labels=None, ref=None):
        ref = sc.add_symbol(b, pid, x, y, value, ref=ref, rot=rot, mirror=mirror)
        if labels is not None:
            b.parts[ref].pin_labels = dict(labels)
        return ref

    u1 = part("DIP8_N", 30, 12, "NE555", labels=library.pinout_presets(library.BUILTIN["DIP8_N"])[0][1])
    j1 = part("TERM_5.08_2", 4, 6, "9V", labels=library.pinout_presets(library.BUILTIN["TERM_5.08_2"])[0][1])
    part("R_0.25W_10.16", 44, 6, "1k")                       # R1
    part("R_0.25W_10.16", 48, 13, "47k", rot=90)             # R2, vertical
    part("R_0.25W_10.16", 24, 14, "470", mirror=True)        # R3
    part("C_ELEC_5", 22, 20, "10u", rot=90)                  # C1, + at the top
    part("C_DISC_5.08", 45, 15, "10n", rot=90)               # C2
    part("LED5", 14, 14, "LED", mirror=True, ref="D1")               # D1, anode on the right
    assert (u1, j1) == ("U1", "J1")
    pos = sc.pin_positions(b)
    for pin, net in (("J1.1", "VCC"), ("U1.8", "VCC"), ("U1.4", "VCC"), ("R1.1", "VCC"),
                     ("J1.2", "GND"), ("U1.1", "GND"), ("C1.2", "GND"), ("C2.2", "GND"), ("D1.1", "GND")):
        sc.add_label(b, pos[pin][0], pos[pin][1], net, "power")
    sc.add_wire(b, [pos["R1.2"], (48, 6), (48, 13), pos["U1.7"]])          # DIS: R1 - R2 - pin 7
    sc.add_wire(b, [pos["R2.2"], (48, 20), pos["C1.1"]])                   # THR: R2 - C1 +
    sc.add_wire(b, [pos["U1.6"], (43, 14), (43, 20)])                      # pin 6 joins that wire
    sc.add_wire(b, [pos["U1.2"], (27, 13), (27, 20)])                      # TRIG: pin 2 joins it too
    sc.add_wire(b, [pos["U1.5"], pos["C2.1"]])                             # CV
    sc.add_wire(b, [pos["U1.3"], pos["R3.1"]])                             # OUT
    sc.add_wire(b, [pos["R3.2"], pos["D1.2"]])                             # LED anode
    for x, y, net in ((28, 14, "OUT"), (42, 13, "DIS"), (43, 18, "THR"), (41, 15, "CV")):
        sc.add_label(b, x, y, net, "net")
    return b


def regulator_7805() -> Board:
    """7805 power supply with a wide (high-current) rail, to show wide traces and TO-220 deadbug pads."""
    b = Board(70, 45, "5 V regulator")
    b.settings.classes["High current"] = 3.0
    b.add_part("TERM_5.08_2", 5.08, 30.48, rot=90, ref="J1", value="12V in")
    b.add_part("TO220_3", 25.4, 20.32, ref="U1", value="7805", style="dead")
    b.add_part("C_ELEC_5", 15.24, 8.89, ref="C1", value="470u")
    b.add_part("C_ELEC_5", 38.1, 8.89, ref="C2", value="100u")
    b.add_part("D_DO41_10.16", 12.7, 35.56, ref="D1", value="1N4007")
    b.add_part("TERM_5.08_2", 50.8, 30.48, rot=90, ref="J2", value="5V out")
    _net(b, "VIN", "J1.1", "D1.1", cls="Power")
    _net(b, "VRAW", "D1.2", "C1.1", "U1.1", cls="High current")
    _net(b, "GND", "J1.2", "C1.2", "U1.2", "C2.2", "J2.2", cls="High current")
    _net(b, "V5", "U1.3", "C2.1", "J2.1", cls="High current")
    return b


def power_oscillator() -> Board:
    """555 astable driving a TO-220 power transistor into a coil (a typical high-voltage-driver
    layout). Shows pin labels, standing resistors and a rigid power trunk from Q1 to J1."""
    from .library import BUILTIN, pinout_presets
    b = Board(60, 50, "555 power oscillator")
    # 2 mm: a wider trace cannot leave the middle pin of a TO-220 (2.54 mm pitch) with 0.3 mm clearance
    b.settings.classes["High current"] = 2.0
    b.add_part("DIP8_N", 22.86, 33.02, ref="U1", value="NE555")
    b.add_part("TERM_5.08_2", 20.32, 45.72, ref="J1", value="12V")
    b.add_part("TERM_5.08_2", 43.18, 10.16, ref="J2", value="Coil")
    b.add_part("C_FILM_5", 12.7, 33.02, rot=270, ref="C1", value="10n")
    b.add_part("R_V_0.25W_2.54", 38.1, 33.02, ref="R1", value="1k")
    b.add_part("R_V_0.25W_2.54", 38.1, 27.94, ref="R2", value="10k")
    b.add_part("R_V_0.25W_2.54", 12.7, 20.32, ref="R3", value="220")
    b.add_part("TO220_3", 7.62, 7.62, ref="Q1", value="NPN power")
    b.add_part("D_DO41_10.16", 30.48, 20.32, ref="D1", value="1N4007")
    b.parts["U1"].pin_labels = dict(pinout_presets(BUILTIN["DIP8_N"])[0][1])
    b.parts["Q1"].pin_labels = dict(pinout_presets(BUILTIN["TO220_3"])[0][1])
    b.parts["J1"].pin_labels = {"1": "-", "2": "+"}
    _net(b, "GND", "J1.1", "Q1.3", "C1.2", "U1.1", cls="High current")
    b.set_rigid("Q1.3", "J1.1")
    _net(b, "VCC", "J1.2", "U1.8", "U1.4", "R1.1", "J2.1", "D1.1", cls="Power")
    _net(b, "DIS", "R1.2", "U1.7", "R2.1")
    _net(b, "THR", "R2.2", "U1.6", "U1.2", "C1.1")
    _net(b, "OUT", "U1.3", "R3.1")
    _net(b, "BASE", "R3.2", "Q1.1")
    _net(b, "COIL", "Q1.2", "J2.2", "D1.2", cls="High current")
    return b


def rf_oscillator() -> Board:
    """Colpitts oscillator built deadbug style on islands: ground fill over the board, every other
    net an island, every pad a surface (no-drill) pad. Shows Board > Ground fill."""
    from .library import BUILTIN, pinout_presets
    b = Board(50, 40, "RF oscillator (islands)")
    b.settings.island_mode = True
    b.settings.island_grow = 1.5
    for pid, x, y, rot, ref, val in (
            ("TO92", 25.4, 20.32, 0, "Q1", "2N3904"),
            ("R_V_0.25W_2.54", 12.7, 30.48, 0, "R1", "47k"),
            ("R_V_0.25W_2.54", 12.7, 20.32, 90, "R2", "10k"),
            ("R_V_0.25W_2.54", 22.86, 10.16, 90, "R3", "1k"),
            ("C_DISC_2.54", 12.7, 10.16, 90, "C5", "10n"),
            ("C_DISC_2.54", 31.75, 12.7, 0, "C2", "47p"),
            ("C_DISC_2.54", 31.75, 5.08, 0, "C3", "100p"),
            ("L_RAD_5", 33.02, 30.48, 0, "L1", "1uH"),
            ("C_DISC_2.54", 40.64, 21.59, 90, "C6", "10p"),
            ("C_DISC_2.54", 22.86, 33.02, 0, "C4", "100n"),
            ("HDR_1x2", 5.08, 33.02, 90, "J1", "9V"),
            ("HDR_1x2", 45.72, 10.16, 90, "J2", "RF out")):
        b.add_part(pid, x, y, rot=rot, ref=ref, value=val, style="dead")
    b.parts["Q1"].pin_labels = dict(pinout_presets(BUILTIN["TO92"])[0][1])
    b.parts["J1"].pin_labels = {"1": "-", "2": "+"}
    b.parts["J2"].pin_labels = {"1": "GND", "2": "OUT"}
    _net(b, "GND", "J1.1", "R2.2", "R3.2", "C3.2", "C5.2", "C4.2", "J2.1", cls="Power")
    _net(b, "VCC", "J1.2", "R1.1", "L1.1", "C4.1", cls="Power")
    _net(b, "BASE", "Q1.2", "R1.2", "R2.1", "C5.1")
    _net(b, "EMIT", "Q1.1", "R3.1", "C3.1", "C2.2")
    _net(b, "COLL", "Q1.3", "L1.2", "C2.1", "C6.1")
    _net(b, "OUT", "C6.2", "J2.2")
    return b


def manhattan_amp() -> Board:
    """Common-emitter RF amplifier built Manhattan style: hand-placed copper islands (no traces at all)
    on a ground fill, every pad a surface pad. Shows the Island tool."""
    from .board import Island
    b = Board(60, 36, "Manhattan RF amplifier")
    b.settings.island_mode = True
    b.settings.island_grow = 0.0
    for pid, x, y, rot, ref, val in (
            ("PAD_2.5", 6.35, 11.43, 0, "P1", "RF in"),
            ("C_DISC_5.08", 11.43, 11.43, 0, "C1", "1n"),
            ("R_V_0.25W_5.08", 19.05, 11.43, 90, "R2", "10k"),
            ("R_V_0.25W_5.08", 23.495, 11.43, 270, "R1", "47k"),
            ("TO92", 25.4, 22.86, 0, "Q1", "2N3904"),
            ("L_RAD_5", 40.64, 5.08, 90, "L1", "10uH"),
            ("C_DISC_5.08", 43.18, 27.94, 0, "C2", "1n"),
            ("C_DISC_5.08", 34.29, 5.08, 90, "C3", "100n"),
            ("PAD_2.5", 25.4, 5.08, 0, "P3", "+9V"),
            ("PAD_2.5", 53.34, 27.94, 0, "P2", "RF out"),
            ("PAD_2.5", 8.89, 30.48, 0, "P4", "GND")):
        b.add_part(pid, x, y, rot=rot, ref=ref, value=val, style="dead")
    for x, y, w, h in ((8.89, 11.43, 8.89, 3.81),        # RF in
                       (21.59, 11.43, 11.43, 3.81),      # base
                       (27.94, 17.15, 1.8, 12.7),        # base, up to Q1
                       (31.75, 5.08, 20.32, 3.81),       # +9 V rail
                       (30.48, 25.4, 1.8, 6.35),         # collector, up from Q1
                       (38.1, 27.94, 15.24, 3.81),       # collector
                       (40.64, 18.0, 3.81, 17.0),        # collector, down to L1
                       (51.5, 27.94, 9.0, 3.81)):        # RF out
        b.islands.append(Island(x, y, w, h))
    for name, pins in (("IN", ("P1.1", "C1.1")), ("BASE", ("C1.2", "R2.1", "R1.1", "Q1.2")),
                       ("VCC", ("P3.1", "R1.2", "L1.1", "C3.1")), ("COLL", ("Q1.3", "L1.2", "C2.1")),
                       ("OUT", ("C2.2", "P2.1")), ("GND", ("Q1.1", "R2.2", "C3.2", "P4.1"))):
        for p in pins[1:]:
            b.connect(pins[0], p, name)
    b.touch()
    return b


def smd_regulator() -> Board:
    """5 V regulator built with the SMD parts: SOT-223 LM1117, tantalum caps, an SMA diode and an
    0805 LED resistor, plus two through-hole headers. SMD parts sit on the copper side, so they are
    mirrored in the component-side view (press M to see them as you solder)."""
    from .library import BUILTIN, pinout_presets
    b = Board(45, 30, "SMD regulator")
    b.settings.classes["Power"] = 1.2        # SMD pads are small: 2 mm power traces would swallow them
    b.add_part("HDR_1x2", 5.08, 20.32, rot=90, ref="J1", value="9-12V in")
    b.add_part("SMD_D_SMA", 10.16, 7.62, ref="D1", value="S1M")
    b.add_part("SMD_TANT_B", 15.24, 20.32, rot=270, ref="C1", value="10u")
    b.add_part("SMD_SOT223", 26.67, 17.78, ref="U1", value="LM1117-5")
    b.add_part("SMD_TANT_B", 34.29, 20.32, rot=270, ref="C2", value="22u")
    b.add_part("SMD_CHIP_0805", 25.4, 6.35, ref="R1", value="1k")
    b.add_part("SMD_CHIP_0805", 33.02, 6.35, ref="D2", value="LED 0805")
    b.add_part("HDR_1x2", 40.64, 20.32, rot=90, ref="J2", value="5V out")
    b.parts["U1"].pin_labels = dict(pinout_presets(BUILTIN["SMD_SOT223"])[0][1])
    b.parts["J1"].pin_labels = {"1": "-", "2": "+"}
    b.parts["J2"].pin_labels = {"1": "-", "2": "+"}
    _net(b, "GND", "J1.1", "C1.2", "U1.1", "C2.2", "J2.1", "D2.1", cls="Power")
    _net(b, "VIN", "J1.2", "D1.2", cls="Power")
    _net(b, "VRAW", "D1.1", "C1.1", "U1.3", cls="Power")
    _net(b, "V5", "U1.2", "U1.4", "C2.1", "J2.2", "R1.1", cls="Power")
    _net(b, "LED", "R1.2", "D2.2")
    return b


def logic_dip14(seed: int = 7) -> Board:
    """Two DIP-14 gates, a DIP-8 and a few passives; many signals, so jumpers may appear."""
    b = Board(80, 60, "Logic mix")
    b.add_part("DIP14_N", 10.16, 50.8, ref="U1", value="74HC00")
    b.add_part("DIP14_N", 35.56, 50.8, ref="U2", value="74HC14")
    b.add_part("DIP8_N", 60.96, 50.8, ref="U3", value="NE555")
    for i in range(4):
        b.add_part("R_0.25W_10.16", 10.16 + i * 15.24, 10.16, ref="R%d" % (i + 1), value="10k")
    b.add_part("HDR_1x4", 50.8, 22.86, ref="J1")
    _net(b, "VCC", "U1.14", "U2.14", "U3.8", "U3.4", "J1.1", cls="Power")
    _net(b, "GND", "U1.7", "U2.7", "U3.1", "J1.2", cls="Power")
    _net(b, "A", "U1.3", "U2.1", "R1.1")
    _net(b, "B", "U1.6", "U2.3", "R2.1")
    _net(b, "C", "U2.2", "U3.2", "R3.1")
    _net(b, "D", "U2.4", "U3.3", "J1.3")
    _net(b, "E", "U1.1", "U1.2", "R4.1")
    _net(b, "F", "U1.4", "U1.5", "J1.4")
    _net(b, "G", "U1.9", "U2.5", "R1.2")
    _net(b, "H", "U1.10", "U2.9", "R2.2")
    return b


def random_board(n_parts: int = 12, seed: int = 1, w: float = 120, h: float = 80) -> Board:
    """Stress-test board: random resistors and DIPs with random 2-4 pin nets."""
    rnd = random.Random(seed)
    b = Board(w, h, "Random %d" % n_parts)
    kinds = ["DIP8_N", "DIP14_N", "R_0.25W_10.16", "R_0.25W_10.16", "C_DISC_5.08", "HDR_1x4"]
    placed = []
    tries = 0
    while len(placed) < n_parts and tries < 2000:
        tries += 1
        kid = rnd.choice(kinds)
        x = round(rnd.uniform(8, w - 25) / 1.27) * 1.27
        y = round(rnd.uniform(15, h - 8) / 1.27) * 1.27
        pl = b.add_part(kid, x, y)
        r = b.court_rect(pl.ref)
        ok = r[0] > 2 and r[1] > 2 and r[2] < w - 2 and r[3] < h - 2
        for q in placed:
            r2 = b.court_rect(q)
            if not (r[2] + 2 < r2[0] or r2[2] + 2 < r[0] or r[3] + 2 < r2[1] or r2[3] + 2 < r[1]):
                ok = False
        if ok:
            placed.append(pl.ref)
        else:
            b.remove_part(pl.ref)
    pins = [p for p in b.all_pins()]
    rnd.shuffle(pins)
    n_nets = max(3, len(pins) // 4)
    for i in range(n_nets):
        k = rnd.choice([2, 2, 3])
        grp = [pins.pop() for _ in range(min(k, len(pins)))]
        if len(grp) >= 2:
            _net(b, "S%d" % i, *grp)
    return b


def xiao_logger() -> Board:
    """A tiny data logger: Seeed XIAO ESP32-C3, a 0.96 inch I2C OLED mounted MIRRORED under the board
    (screen facing out of the copper side, so the board can sit flat in a box lid), the blue SPI micro
    SD module, a button and a 4-pin sensor header."""
    from .library import BUILTIN, default_pin_labels
    b = Board(80, 60, "XIAO logger")
    b.add_part("MOD_XIAO_C3", 10.16, 50.8, ref="U1", value="XIAO ESP32-C3")
    b.add_part("MOD_OLED096_I2C", 66.04, 55.88, ref="DS1", value="SSD1306")
    b.add_part("MOD_MICROSD_SPI", 40.64, 30.48, rot=90, ref="J1", value="micro SD")
    b.add_part("HDR_1x4", 7.62, 10.16, ref="J2", value="sensor")
    b.add_part("SW_TACT_6", 33.02, 50.8, ref="SW1", value="log")
    b.mirror_part("DS1")

    def pin(ref: str, label: str) -> str:
        labs = default_pin_labels(BUILTIN[b.parts[ref].part_id])
        return "%s.%s" % (ref, next(k for k, v in labs.items() if v == label))
    b.parts["J2"].pin_labels = {"1": "GND", "2": "3V3", "3": "SCL", "4": "SDA"}
    nets = {"GND": [pin("U1", "GND"), pin("DS1", "GND"), pin("J1", "GND"), "J2.1", "SW1.1"],
            "+3V3": [pin("U1", "3V3"), pin("DS1", "VCC"), "J2.2"],
            "+5V": [pin("U1", "5V"), pin("J1", "VCC")],
            "SCL": [pin("U1", "D5"), pin("DS1", "SCL"), "J2.3"], "SDA": [pin("U1", "D4"), pin("DS1", "SDA"), "J2.4"],
            "SCK": [pin("U1", "D8"), pin("J1", "SCK")], "MISO": [pin("U1", "D9"), pin("J1", "MISO")],
            "MOSI": [pin("U1", "D10"), pin("J1", "MOSI")], "SD_CS": [pin("U1", "D2"), pin("J1", "CS")],
            "BTN": [pin("U1", "D3"), "SW1.4"]}
    for name, pins in nets.items():
        for p in pins[1:]:
            b.connect(pins[0], p, name)
    b.touch()
    return b


def breakout(module_id: str, title: str, value: str) -> Board:
    """A breakout board for a "postage stamp" ESP32 module with castellated pins in two columns.

    Built with the app's own parts and nets, the way a person would:
    - the module (U1) sits in the middle; no copper under its body (many of these modules have pads
      or a battery connector on the back, so the bare space is on purpose);
    - every module pin gets a hole strip (BRK_STRIP4_LEAD): one bar of copper with 4 holes, touching
      the module's pad. Each strip is through-hole AND flat copper, so a GPIO has four places to
      connect (pin header, wire, an SMD part), besides the module itself;
    - three vertical rails of 6 holes on the right: 3V3, GND, 5V (stepped, so each power row reaches its rail);
    - power in through a 2-pin screw terminal OR a 2-pin header, both on 5V and GND (fit one).
    """
    from .library import BUILTIN, default_pin_labels, STRIP_TAIL
    mod = BUILTIN[module_id]
    labs = default_pin_labels(mod)
    xs = sorted({round(p.x, 3) for p in mod.pads})
    xl, xr = xs[0], xs[-1]
    ys = [p.y for p in mod.pads]
    top_off, span = max(ys), max(ys) - min(ys)           # pin rows hang below the first pin
    rail_n = 6
    rail_len = (rail_n - 1) * 2.54 + 1.8
    reach = 4 * 2.54 + 0.9                               # from a module pad to the far end of its strip
    margin = 3.0
    pin_by_label = {}
    for p in mod.pads:
        pin_by_label[labs[p.name]] = p.name
    # the rails go on the side of the module where its power pins are
    power_x = [mod.pad(pin_by_label[l]).x for l in ("5V", "GND", "3V3")]
    on_right = sum(abs(x - xr) < 1e-3 for x in power_x) >= 2
    if on_right:
        left_x = margin + reach                          # module pad column (left) on the board
        right_x = left_x + (xr - xl)
        rails = [right_x + reach + 1.9 + 2.54 * k for k in range(3)]       # nearest first
        width = round(rails[-1] + 0.9 + margin + 0.5)
    else:
        left_x = margin + 0.9 + 2 * 2.54 + 1.9 + reach
        right_x = left_x + (xr - xl)
        rails = [left_x - reach - 1.9 - 2.54 * k for k in range(3)]
        width = round(right_x + reach + margin + 0.5)
    jy = 5.2                                             # the power connectors, below the module
    top_y = jy - mod.court[1] + 3.4                      # the first pin row: the module body ends 3.4 mm above the connectors
    height = round(top_y + mod.court[3] + 0.4, 1)
    b = Board(width, height, title)
    b.add_part(module_id, left_x, top_y + (0 if top_off == 0 else -top_off), ref="U1", value=value, style="mixed")
    u1 = b.parts["U1"]
    # one hole strip on every module pin, running outwards from its column
    strips = {}
    for k, p in enumerate(sorted(mod.pads, key=lambda q: int(q.name))):
        col_left = abs(p.x - xl) < 1e-3
        px, py = u1.x + p.x, u1.y + p.y
        ref = "TP%d" % (k + 1)
        if col_left:
            b.add_part("BRK_STRIP4_LEAD", px - STRIP_TAIL, py, 180, ref=ref)
        else:
            b.add_part("BRK_STRIP4_LEAD", px + STRIP_TAIL, py, 0, ref=ref)
        b.parts[ref].pin_labels = {"1": labs[p.name]}
        strips[p.name] = ref
    # rails: three vertical bars of 8 holes beside the strips, stepped so that each power row reaches its
    # rail with a short straight trace and no rail is in the way of another: the rail for the lowest
    # power row (3V3) is the nearest, the one for the top row (5V) the farthest
    rows = {lab: u1.y + mod.pad(pin_by_label[lab]).y for lab in ("5V", "GND", "3V3")}
    order = sorted(rows, key=lambda lab: -rows[lab])                 # top row first: 5V, GND, 3V3
    rail_of = {}
    rail_refs = []
    for k, lab in enumerate(reversed(order)):                        # nearest column = lowest row
        ref = "RL%d" % (k + 1)
        y_top_end = rows[lab] + 0.9
        b.add_part("BRK_STRIP6", rails[k], y_top_end - rail_len / 2.0, 90, ref=ref)
        b.parts[ref].pin_labels = {"1": lab}
        rail_of[lab] = ref
        rail_refs.append(ref)
    # power in: the same two nets on a screw terminal and on a header; fit one
    j1x, j2x = (left_x - 4.0, left_x + 9.0) if on_right else (right_x - 1.08, right_x - 11.54)   # on the rails' side
    b.add_part("TERM_5.08_2", j1x, jy, 0, ref="J1", value="2-pin screw terminal (fit one)")
    b.add_part("HDR_1x2", j2x, jy, 0, ref="J2", value="2-pin header (fit one)")
    b.parts["J1"].pin_labels = {"1": "5V", "2": "GND"}
    b.parts["J2"].pin_labels = {"1": "5V", "2": "GND"}
    plus = {"+3V3": "3V3", "+5V": "5V", "GND": "GND"}
    for name, lab in plus.items():
        mpin = "U1.%s" % pin_by_label[lab]
        spin = "%s.1" % strips[pin_by_label[lab]]
        rpin = "%s.1" % rail_of[lab]
        b.connect(mpin, spin, name)                       # the module pad and its strip touch: one piece of copper
        b.connect(mpin, rpin, name)                       # the strip reaches its rail with a short trace
        if name != "+3V3":
            j = ("J1.1", "J2.1") if name == "+5V" else ("J1.2", "J2.2")
            b.connect(rpin, j[0], name, rigid=True)       # power in goes straight to the rail
            b.connect(j[0], j[1], name)
    for lab, pn in pin_by_label.items():
        if lab not in plus:
            b.connect("U1.%s" % pn, "%s.1" % strips[pn], lab)
    b.touch()
    return b


def breakout_xiao() -> Board:
    return breakout("MOD_XIAO_S3", "Breakout: XIAO ESP32-S3 / C3", "XIAO ESP32-S3 or C3")


def breakout_supermini() -> Board:
    return breakout("MOD_ESP32C3_SUPERMINI", "Breakout: ESP32-C3 SuperMini", "ESP32-C3 SuperMini")


def breakout_s3zero() -> Board:
    return breakout("MOD_ESP32S3_ZERO", "Breakout: ESP32-S3-Zero", "ESP32-S3-Zero")


def antenna_433() -> Board:
    """A 433.92 MHz meander antenna on a bare test board: a two-pin header brings the radio's RF pin and its
    ground to the antenna's feed and ground pins; the ground fill stops at the antenna's keep-out box."""
    b = Board(50, 50, "433 MHz antenna test board")
    b.settings.island_mode = True
    b.add_part("ANT_MEANDER_433", 10.0, 6.0, ref="ANT1")
    b.add_part("HDR_1x2", 44.0, 8.0, rot=90, ref="J1", value="RF in")
    b.parts["J1"].pin_labels = {"1": "RF", "2": "GND"}
    _net(b, "RF", "J1.1", "ANT1.1")
    _net(b, "GND", "J1.2", "ANT1.2", "ANT1.3", cls="Power")
    b.touch()
    return b


def coil_demo() -> Board:
    """A 30 x 20 mm PCB coil from the coil generator (1.5 uH wanted) with a header for the leads and a disc
    capacitor footprint that tunes it to 13.56 MHz. The coil's inner end is carried out by a wire between its
    pins 2 and 3 (the part counts them as joined)."""
    from . import coil
    res = coil.design(30.0, 20.0, want_uH=1.5, freq_MHz=13.56)
    part = coil.coil_part(res)
    b = Board(60, 50, "PCB coil 13.56 MHz")
    b.defs[part.id] = part
    b.add_part(part.id, 10.0, 15.0, ref="L1", value="%.2f uH" % res.inductance_uH)
    b.add_part("C_DISC_2.54", 24.0, 5.0, ref="C1", value="%.0f pF" % res.cap_pF)
    b.add_part("HDR_1x2", 38.0, 5.0, ref="J1", value="leads")
    b.parts["J1"].pin_labels = {"1": "A", "2": "B"}
    _net(b, "A", "L1.1", "C1.1", "J1.1")
    b.connect("L1.3", "C1.2")
    b.connect("L1.3", "J1.2")
    b.rename_net(b.net_of("L1.3").name, "B")
    b.touch()
    return b


DEMOS: Dict[str, Callable[[], Board]] = {
    "555 LED flasher": flasher_555,
    "Sketch: 555 LED flasher (draw first, then Place and route from sketch)": sketch_555,
    "5 V regulator": regulator_7805,
    "555 power oscillator": power_oscillator,
    "Logic mix": logic_dip14,
    "RF oscillator (ground fill, routed)": rf_oscillator,
    "Manhattan RF amplifier (copper islands)": manhattan_amp,
    "SMD regulator (SMD parts)": smd_regulator,
    "XIAO ESP32-C3 logger (OLED mirrored under the board)": xiao_logger,
    "Breakout: XIAO ESP32-S3 / C3 (hole strips, rails, power in)": breakout_xiao,
    "Breakout: ESP32-C3 SuperMini": breakout_supermini,
    "Breakout: ESP32-S3-Zero": breakout_s3zero,
    "433 MHz meander antenna (keep-out, ground fill)": antenna_433,
    "PCB coil from the generator (1.5 uH, 13.56 MHz tuning)": coil_demo,
}
