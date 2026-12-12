# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Command line: open the editor in your web browser (the default since 0.8.0), the optional
tkinter desktop window, or route and export boards without any window.

    python3 src/main.py                    the editor in your browser (local server on 127.0.0.1)
    python3 src/main.py board.solotrace    the same, with that board open
    python3 src/main.py desktop [board]    the old tkinter desktop window (needs tkinter)
    python3 src/main.py --tk [board]       the same
"""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import APP_NAME, __version__, title


def _load(path: str):
    from .board import Board
    return Board.load(path)


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--version" in argv or "-V" in argv:
        print("%s  [WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN]" % title())
        return 0
    cmds = {"route", "place", "export", "demo", "drc", "islands", "coil", "datasheet", "selftest"}
    if argv and argv[0] == "web":
        argv = argv[1:]
    want_tk = bool(argv) and argv[0] in ("desktop", "tk") or "--tk" in argv or "--desktop" in argv
    if not argv or argv[0] not in cmds:
        argv = [a for a in argv if a not in ("--web", "--tk", "--desktop")]
        if argv and argv[0] in ("desktop", "tk"):
            argv = argv[1:]
        if not want_tk:
            from .web.server import main as web_main
            return web_main(argv)
        try:
            import tkinter  # noqa: F401
            from .app import main as gui_main
        except ImportError as exc:
            print("%s: the desktop window needs Python's tkinter, which is missing or broken here (%s). Opening "
                  "the editor in your browser instead (it is the same editor)." % (APP_NAME, exc), file=sys.stderr)
            from .web.server import main as web_main
            return web_main(argv)
        try:
            return gui_main(argv)
        except Exception as exc:          # noqa: BLE001 - e.g. tkinter present but no display / broken Tcl
            if "tkinter" in type(exc).__module__ or type(exc).__name__ == "TclError":
                print("%s: the tkinter window could not open (%s). Opening the editor in your browser instead."
                      % (APP_NAME, exc), file=sys.stderr)
                from .web.server import main as web_main
                return web_main(argv)
            raise
    ap = argparse.ArgumentParser(prog="solotrace", description="%s command line (work in progress)" % APP_NAME)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("demo", help="write an example board")
    p.add_argument("name", nargs="?", default="555 LED flasher")
    p.add_argument("out")
    p = sub.add_parser("place", help="auto-place a board")
    p.add_argument("board")
    p.add_argument("out")
    p.add_argument("--seconds", type=float, default=20.0)
    p.add_argument("--placer", choices=["anneal", "routability"], help="default: the board's setting")
    p = sub.add_parser("route", help="auto-route a board")
    p.add_argument("board")
    p.add_argument("out")
    p.add_argument("--no-jumpers", action="store_true")
    p.add_argument("--algorithm", choices=["auto", "classic", "negotiated"], help="default: the board's setting")
    p = sub.add_parser("islands", help="turn the ground fill (RF / Manhattan boards) on or off")
    p.add_argument("board")
    p.add_argument("out")
    p.add_argument("--off", action="store_true", help="turn island mode off")
    p.add_argument("--net", default="", help="ground net (default: guess GND, 0V, VSS..., else the biggest net)")
    p.add_argument("--gap", type=float, default=0.6, help="gap round each island, mm")
    p.add_argument("--grow", type=float, default=1.0, help="make islands fatter by up to this, mm")
    p.add_argument("--deadbug", action="store_true", help="also make every pad a deadbug pad (no holes)")
    p.add_argument("--keep-floating", action="store_true", help="keep pieces of fill no ground pin sits on")
    p = sub.add_parser("drc", help="design rule check")
    p.add_argument("board")
    p = sub.add_parser("export", help="write manufacturing files")
    p.add_argument("board")
    p.add_argument("--gerber")
    p.add_argument("--pdf")
    p.add_argument("--svg")
    p.add_argument("--bom")
    p.add_argument("--no-mirror", action="store_true", help="print the design view instead of the copper side")
    p.add_argument("--laser")
    p.add_argument("--print-resist", metavar="FILE", help="VERY EXPERIMENTAL: G-code for a 3D-printed etch resist")
    p.add_argument("--i-understand-this-can-wreck-my-printer", action="store_true", dest="resist_ack")
    p.add_argument("--board-thickness", type=float, default=1.6)
    p.add_argument("--z-offset", type=float, default=0.0)
    p.add_argument("--mode", choices=["negative", "isolation", "positive"], default="negative")
    p.add_argument("--comp", type=float, default=0.0, help="trace adjust, mm per side")
    p.add_argument("--gap", type=float, default=0.6)
    p.add_argument("--interval", type=float, default=0.08)
    p.add_argument("--feed", type=float, default=1500.0)
    p.add_argument("--power", type=float, default=70.0)
    p = sub.add_parser("coil", help="design a PCB coil: give the size and EITHER --uh OR --turns")
    p.add_argument("--width", type=float, required=True, help="outer width, mm")
    p.add_argument("--height", type=float, required=True, help="outer height, mm")
    p.add_argument("--uh", type=float, help="inductance wanted, uH (finds the turns)")
    p.add_argument("--turns", type=int, help="number of turns (works out the inductance)")
    p.add_argument("--track", type=float, default=0.5, help="track width, mm")
    p.add_argument("--gap", type=float, default=0.4, help="smallest gap between turns, mm")
    p.add_argument("--thick", type=float, default=35.0, help="copper thickness, um")
    p.add_argument("--freq", type=float, default=0.0, help="MHz: also print the parallel capacitor that tunes it")
    p.add_argument("--save", action="store_true", help="save it as a part under My parts")
    p = sub.add_parser("datasheet", help="read a datasheet PDF: guess the package and the pin names")
    p.add_argument("pdf", help="the datasheet PDF")
    p.add_argument("--footprint", help="footprint id to use instead of the guess (e.g. DIP8_N, TO126_3)")
    p.add_argument("--labels", help="pin labels to use instead of the ones read, pin 1 first")
    p.add_argument("--name", help="part name instead of the one guessed")
    p.add_argument("--save", action="store_true", help="save it as a part under My parts")
    sub.add_parser("selftest")
    a = ap.parse_args(argv)
    if a.cmd == "demo":
        from .demos import DEMOS
        if a.name not in DEMOS:
            print("Unknown example. Choose one of: " + ", ".join(DEMOS))
            return 2
        DEMOS[a.name]().save(a.out)
        print("wrote", a.out)
    elif a.cmd == "coil":
        from . import coil, library
        if (a.uh is None) == (a.turns is None):
            print("Give EITHER --uh OR --turns.")
            return 2
        v = {"mode": "uh" if a.uh is not None else "turns", "width": a.width, "height": a.height,
             "uh": a.uh, "turns": a.turns, "track": a.track, "gap": a.gap, "thick": a.thick, "freq": a.freq}
        try:
            res = coil.design_from_values(v)
        except ValueError as exc:
            print(exc)
            return 2
        print(res.summary())
        if res.ok and a.save:
            print("saved", library.save_user_part(coil.coil_part(res)))
        return 0 if res.ok else 1
    elif a.cmd == "datasheet":
        import os as _os
        import sys as _sys
        from . import datasheet, library
        try:
            with open(a.pdf, "rb") as fh:
                data = fh.read()
            res = datasheet.analyse(data, _os.path.basename(a.pdf),
                                    progress=lambda i, n: print("  page %d of %d" % (i, n), file=_sys.stderr, flush=True))
        except (OSError, datasheet.PdfError) as exc:
            print("Could not read %s: %s" % (a.pdf, exc))
            return 2
        key = a.footprint or res.best_key()
        print("Part name:  %s" % (a.name or res.name))
        print("Footprints: " + ("; ".join(k for k, _t in res.footprint_choices()[:8]) or "(none found)"))
        if not key or datasheet.footprint_for(key) is None:
            print(res.report())
            print("No footprint: give one with --footprint.")
            return 1
        labels = a.labels or res.labels_text(key)
        print("Footprint:  %s" % key)
        print("Pin labels: %s" % labels)
        print(res.report(key))
        if a.save:
            print("saved", library.save_user_part(datasheet.make_part(key, labels, a.name or res.name, _os.path.basename(a.pdf))))
        return 0
    elif a.cmd == "place":
        from .placer import auto_place
        b = _load(a.board)
        if b.islands:
            print("WARNING: this board has copper islands; auto-place moves parts but not islands, so pins will "
                  "end up off their islands. Check (drc) the result.")
        r = auto_place(b, time_limit=a.seconds, mode=a.placer or b.settings.placer)
        b.clear_auto_routes()
        b.save(a.out)
        print(r.summary())
    elif a.cmd == "route":
        from .router import AutoRouter, RouteOptions
        b = _load(a.board)
        r = AutoRouter(b, RouteOptions(use_jumpers=not a.no_jumpers, algorithm=a.algorithm or b.settings.router)).route_all()
        b.save(a.out)
        print(r.summary())
        return 0 if r.complete else 1
    elif a.cmd == "islands":
        from .islands import ground_net, make_pads_deadbug
        b = _load(a.board)
        st = b.settings
        st.island_mode = not a.off
        st.island_net, st.island_gap, st.island_grow = a.net, a.gap, a.grow
        st.island_drop_floating = not a.keep_floating
        if a.net and a.net not in b.nets:
            print("No net called %s. Nets: %s" % (a.net, ", ".join(b.nets)))
            return 2
        if a.deadbug:
            print("deadbug pads on %d part(s)" % make_pads_deadbug(b))
        g = ground_net(b)
        if g:
            b.traces = [t for t in b.traces if t.manual or t.net != g]
        b.touch()
        b.save(a.out)
        print("ground fill %s%s" % ("off" if a.off else "on", "" if a.off else ", on net %s" % g))
    elif a.cmd == "drc":
        from .drc import run_drc, summarize
        iss = run_drc(_load(a.board))
        for i in iss:
            print(i)
        print(summarize(iss))
        return 1 if any(i.severity == "error" for i in iss) else 0
    elif a.cmd == "export":
        b = _load(a.board)
        if a.gerber:
            from .gerber import write_zip
            print("gerber:", ", ".join(write_zip(b, a.gerber)))
        if a.pdf:
            from .render import to_pdf
            open(a.pdf, "wb").write(to_pdf(b, mirror=not a.no_mirror))
        if a.svg:
            from .render import to_svg
            open(a.svg, "w", encoding="utf-8").write(to_svg(b, mirror=not a.no_mirror))
        if a.bom:
            from .render import to_bom_csv
            open(a.bom, "w", encoding="utf-8").write(to_bom_csv(b))
        if a.print_resist:
            from .printresist import PrintResistOptions, PrintResistError, generate as resist_generate, DANGER
            print("WARNING:", DANGER)
            try:
                job = resist_generate(b, PrintResistOptions(acknowledge=a.resist_ack, board_thickness=a.board_thickness,
                                                            z_offset=a.z_offset), b.name)
            except PrintResistError as exc:
                print("not made:", exc)
                return 2
            open(a.print_resist, "w", encoding="utf-8", newline="\n").write(job.gcode)
            print("print resist:", job.summary())
        if a.laser:
            from .laser import LaserOptions, generate
            o = LaserOptions(mode=a.mode, trace_comp=a.comp, gap=a.gap, line_interval=a.interval, feed=a.feed, power=a.power)
            job = generate(b, o, b.name)
            open(a.laser, "w", encoding="utf-8", newline="\n").write(job.gcode)
            print("laser:", job.summary())
            for w in job.warnings:
                print("WARNING:", w)
    elif a.cmd == "selftest":
        import unittest
        import os
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "tests")
        suite = unittest.defaultTestLoader.discover(here)
        res = unittest.TextTestRunner(verbosity=1).run(suite)
        return 0 if res.wasSuccessful() else 1
    return 0
