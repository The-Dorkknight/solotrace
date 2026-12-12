# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""0.12.0: the Schematic tab. The drawing's rules (what touches what), how an edit changes the board's nets,
the symbols, save / load, Place and route from sketch, and the real page in Chromium."""
import json
import os
import random
import tempfile
import threading
import time
import unittest

import _path  # noqa: F401

from solotrace import demos, library, schematic as sc, symbols
from solotrace.board import Board
from solotrace.drc import run_drc


def nets(b):
    return {n.name: sorted(n.pins) for n in b.nets.values()}


def pinsets(b):
    return {frozenset(n.pins) for n in b.nets.values()}


def drawn(b):
    return {frozenset(g.pins) for g in sc.groups(b) if len(g.pins) >= 2}


def two_resistors():
    b = Board(70, 50, "t")
    sc.add_symbol(b, "R_0.25W_10.16", 10, 10, "1k")
    sc.add_symbol(b, "R_0.25W_10.16", 20, 10, "2k")
    return b                                   # R1.1 (10,10) R1.2 (14,10) R2.1 (20,10) R2.2 (24,10)


class Connectivity(unittest.TestCase):
    def test_wire_between_pins_joins_them(self):
        b = two_resistors()
        sc.add_wire(b, [[14, 10], [17, 10], [17, 12], [20, 12], [20, 10]])
        self.assertEqual(pinsets(b), {frozenset({"R1.2", "R2.1"})})

    def test_a_wire_that_ends_in_the_air_joins_nothing(self):
        b = two_resistors()
        sc.add_wire(b, [[14, 10], [17, 10]])
        self.assertEqual(b.nets, {})

    def test_crossing_wires_do_not_join_but_a_t_junction_does(self):
        b = two_resistors()
        sc.add_symbol(b, "R_0.25W_10.16", 10, 20, "3k")            # R3.1 (10, 20), R3.2 (14, 20)
        sc.add_wire(b, [[14, 10], [16, 10], [16, 20], [14, 20]])   # R1.2 - R3.2
        sc.add_wire(b, [[20, 10], [20, 15], [12, 15], [12, 16]])   # runs across it at (16, 15) and ends in the air
        self.assertEqual(pinsets(b), {frozenset({"R1.2", "R3.2"})})
        sc.add_wire(b, [[20, 10], [20, 15], [16, 15]])             # ends ON the first wire: a T, joins R2.1
        self.assertEqual(pinsets(b), {frozenset({"R1.2", "R3.2", "R2.1"})})

    def test_labels_with_the_same_name_are_one_net_and_name_it(self):
        b = two_resistors()
        sc.add_label(b, 10, 10, "GND", "power")
        sc.add_label(b, 24, 10, "GND", "power")
        self.assertEqual(nets(b), {"GND": ["R1.1", "R2.2"]})
        self.assertEqual(b.nets["GND"].cls, "Power")
        sc.add_label(b, 14, 10, "SIG")
        sc.add_label(b, 20, 10, "SIG")
        self.assertEqual(nets(b)["SIG"], ["R1.2", "R2.1"])

    def test_rename_label_renames_the_net(self):
        b = two_resistors()
        sc.add_label(b, 14, 10, "A")
        sc.add_label(b, 20, 10, "A")
        sc.rename_label(b, 0, "B")                   # one end renamed: the two are no longer one net
        self.assertEqual(b.nets, {})
        sc.rename_label(b, 1, "B")
        self.assertEqual(nets(b), {"B": ["R1.2", "R2.1"]})


class Sync(unittest.TestCase):
    def test_delete_wire_splits_the_net_again(self):
        b = two_resistors()
        sc.add_wire(b, [[14, 10], [20, 10]])
        self.assertEqual(len(b.nets), 1)
        sc.remove_wire(b, 0)
        self.assertEqual(b.nets, {})

    def test_board_only_connections_survive_edits_that_do_not_touch_them(self):
        b = two_resistors()
        b.connect("R1.1", "R2.2", "KEEP")                          # made in the layout, never drawn
        sc.add_wire(b, [[14, 10], [20, 10]])
        self.assertEqual(nets(b)["KEEP"], ["R1.1", "R2.2"])
        sc.remove_wire(b, 0)
        self.assertEqual(nets(b), {"KEEP": ["R1.1", "R2.2"]})
        und = sc.undrawn(b)
        self.assertEqual(len(und), 1)
        self.assertEqual(und[0]["net"], "KEEP")
        sc.draw_all(b)                                             # draw them as labels
        self.assertEqual(sc.undrawn(b), [])
        self.assertEqual(nets(b), {"KEEP": ["R1.1", "R2.2"]})

    def test_a_split_net_keeps_the_traces_of_the_bigger_part(self):
        b = Board(70, 50, "t")
        for x in (10, 20, 30):
            sc.add_symbol(b, "R_0.25W_10.16", x, 10)
        sc.add_wire(b, [[14, 10], [20, 10]])                       # R1.2 - R2.1
        sc.add_wire(b, [[24, 10], [30, 10]])                       # R2.2 - R3.1
        sc.add_wire(b, [[24, 10], [24, 14], [14, 14], [14, 10]])   # R2.2 also to R1.2: one net of four
        self.assertEqual(len(b.nets), 1)
        name = next(iter(b.nets))
        b.add_trace(name, [(1, 1), (5, 1)], 0.8, manual=True)
        sc.remove_wire(b, 2)
        self.assertEqual(len(b.nets), 2)
        self.assertEqual(len(b.traces), 1)                          # a drawn change never deletes copper

    def test_moving_a_symbol_takes_its_wires_along(self):
        b = two_resistors()
        sc.add_wire(b, [[14, 10], [20, 10]])
        sc.move_symbol(b, "R2", 20, 16)
        self.assertEqual(pinsets(b), {frozenset({"R1.2", "R2.1"})})
        w = sc.data(b)["wires"][0]
        self.assertEqual(w[0], [14, 10])
        self.assertEqual(w[-1], [20, 16])
        for a, c in zip(w, w[1:]):
            self.assertTrue(a[0] == c[0] or a[1] == c[1], "wires stay square")
        sc.move_symbol(b, "R2", 20, 16, rot=90)                    # turning moves the pins too
        self.assertEqual(pinsets(b), {frozenset({"R1.2", "R2.1"})})

    def test_deleting_a_symbol_deletes_the_part(self):
        b = two_resistors()
        sc.add_wire(b, [[14, 10], [20, 10]])
        sc.remove_symbol(b, "R2")
        self.assertNotIn("R2", b.parts)
        self.assertEqual(b.nets, {})

    def test_drawing_that_disagrees_with_the_board_is_reported_and_can_be_synced(self):
        b = two_resistors()
        sc.add_wire(b, [[14, 10], [20, 10]])
        b.disconnect("R2.1")                                       # layout edit
        self.assertEqual(len(sc.mismatch(b)), 1)
        self.assertEqual(sc.sync_to_board(b), 1)
        self.assertEqual(pinsets(b), {frozenset({"R1.2", "R2.1"})})

    def test_random_edits_keep_board_and_drawing_equal(self):
        for seed in range(6):
            rnd = random.Random(seed)
            b = Board(80, 60, "r")
            for k, pid in enumerate(("R_0.25W_10.16", "R_0.25W_10.16", "R_0.25W_10.16", "C_DISC_5.08", "C_DISC_5.08",
                                     "DIP8_N", "LED5")):
                sc.add_symbol(b, pid, 6 + 14 * (k % 4), 6 + 12 * (k // 4))
            for step in range(120):
                op = rnd.random()
                pos = list(sc.pin_positions(b).values())
                if op < 0.40 and pos:
                    a = rnd.choice(pos)
                    c = rnd.choice(pos) if rnd.random() < 0.7 else (a[0] + rnd.randint(-6, 6), a[1] + rnd.randint(-6, 6))
                    sc.add_wire(b, [a, (c[0], a[1]), c])
                elif op < 0.55 and sc.data(b)["wires"]:
                    sc.remove_wire(b, rnd.randrange(len(sc.data(b)["wires"])))
                elif op < 0.70 and pos:
                    p = rnd.choice(pos)
                    sc.add_label(b, p[0], p[1], rnd.choice(("A", "B", "GND", "5V")), rnd.choice(("net", "power")))
                elif op < 0.78 and sc.data(b)["labels"]:
                    sc.remove_label(b, rnd.randrange(len(sc.data(b)["labels"])))
                elif op < 0.92:
                    ref = rnd.choice(sorted(b.parts))
                    s = sc.data(b)["symbols"][ref]
                    sc.move_symbol(b, ref, s["x"] + rnd.randint(-3, 3), s["y"] + rnd.randint(-3, 3),
                                   rnd.choice((None, None, 0, 90, 180, 270)), rnd.choice((None, None, True, False)))
                else:
                    ref = rnd.choice(sorted(b.parts))
                    s = sc.data(b)["symbols"][ref]
                    sc.move_symbol(b, ref, s["x"], s["y"], (s["rot"] + 90) % 360)
                self.assertEqual(pinsets(b), drawn(b), "seed %d step %d" % (seed, step))
                for n in b.nets.values():
                    self.assertGreaterEqual(len(n.pins), 2)


class Symbols(unittest.TestCase):
    def test_every_library_part_has_a_symbol_with_whole_number_pins(self):
        for pid, d in library.all_parts().items():
            if not d.pads:
                continue
            labels = library.default_pin_labels(d)
            sym = symbols.choose(pid, d.prefix, [p.name for p in d.pads], labels, d.name)
            self.assertEqual(sorted(sym.pins), sorted(p.name for p in d.pads), pid)
            for rot in (0, 90, 180, 270):
                for mir in (False, True):
                    g = symbols.place(sym, 7, 9, rot, mir)
                    self.assertEqual(len(set(g["pins"].values())), len(d.pads), "%s pins overlap" % pid)
                    for (x, y) in g["pins"].values():
                        self.assertIsInstance(x, int)

    def test_transistors_use_the_pin_labels(self):
        npn = symbols.choose("TO92", "Q", ["1", "2", "3"], {"1": "E", "2": "B", "3": "C"})
        self.assertEqual(npn.kind, "npn")
        pnp = symbols.choose("TO92", "Q", ["1", "2", "3"], {"1": "E", "2": "B", "3": "C"}, variant="pnp")
        self.assertEqual(pnp.kind, "pnp")
        mos = symbols.choose("TO220_3", "Q", ["1", "2", "3"], {"1": "G", "2": "D", "3": "S"})
        self.assertEqual(mos.kind, "nmos")
        none = symbols.choose("TO92", "Q", ["1", "2", "3"], {})                              # no pinout yet:
        self.assertEqual(none.kind, "npn")                                                    # still a transistor,
        self.assertEqual(sorted(none.pins), ["1", "2", "3"])
        self.assertEqual({sh[3] for sh in none.shapes if sh[0] == "t"}, {"1", "2", "3"})      # legs show pad numbers
        self.assertIn("nmos", none.variants)
        self.assertEqual(symbols.choose("TO92", "Q", ["1", "2", "3"], {}, variant="pmos").kind, "pmos")
        self.assertEqual(symbols.choose("SOT223", "Q", ["1", "2", "3", "4"], {}).kind, "box")  # four legs: a box
        a, k = symbols.choose("LED5", "LED", ["1", "2"], {"1": "K", "2": "A"}).pins["2"], \
            symbols.choose("LED5", "LED", ["1", "2"], {"1": "K", "2": "A"}).pins["1"]
        self.assertLess(a[0], k[0])                                 # anode on the left

    def test_us_style_changes_only_the_drawing(self):
        iec = symbols.resistor(["1", "2"], "iec")
        us = symbols.resistor(["1", "2"], "ansi")
        self.assertEqual(iec.pins, us.pins)
        self.assertNotEqual(iec.shapes, us.shapes)

    def test_changing_pin_labels_makes_the_wires_follow(self):
        b = Board(70, 50, "t")
        q = sc.add_symbol(b, "TO92", 20, 10)
        sc.add_symbol(b, "R_0.25W_10.16", 4, 10)
        sc.remember(b)
        pos = sc.pin_positions(b)
        sc.add_wire(b, [[8, 10], pos["Q1.1"]])                      # R1.2 to the box's pin 1
        self.assertEqual(len(b.nets), 1)
        b.parts[q].pin_labels = {"1": "E", "2": "B", "3": "C"}      # the box becomes a transistor symbol
        sc.refresh_symbol(b, q)
        self.assertEqual(len(b.nets), 1)
        self.assertEqual(pinsets(b), drawn(b))


class FileAndDemo(unittest.TestCase):
    def test_save_and_load_keep_the_drawing(self):
        b = demos.sketch_555()
        path = os.path.join(tempfile.mkdtemp(), "x.solotrace")
        b.save(path)
        c = Board.load(path)
        self.assertEqual(c.schematic, b.schematic)
        self.assertEqual(nets(c), nets(b))
        with open(path) as fh:
            self.assertEqual(json.load(fh)["version"], 2)

    def test_an_old_file_opens_with_symbols_made_for_its_parts(self):
        b = demos.flasher_555()
        self.assertTrue(sc.is_empty(b))
        d = b.to_dict()
        self.assertNotIn("schematic", d)
        c = Board.from_dict(d)
        self.assertTrue(sc.ensure(c))
        self.assertEqual(set(sc.data(c)["symbols"]), set(c.parts))
        self.assertEqual(len(sc.undrawn(c)), sum(len(n.pins) - 1 for n in c.nets.values()))
        sc.draw_all(c)
        self.assertEqual(sc.undrawn(c), [])
        self.assertEqual(pinsets(c), pinsets(b))

    def test_the_sketch_demo_has_the_right_nets(self):
        b = demos.sketch_555()
        got = {frozenset(n.pins) for n in b.nets.values()}
        want = {frozenset(n.pins) for n in demos.flasher_555().nets.values()}
        self.assertEqual(got, want)
        self.assertEqual(len(sc.parked(b)), len(b.parts))


class PlaceAndRoute(unittest.TestCase):
    def test_sketch_to_a_routed_board(self):
        from solotrace.web import session as websession
        tmp = tempfile.mkdtemp()
        websession.CONFIG_DIR = tmp
        websession.CONFIG_FILE = os.path.join(tmp, "config.json")
        websession.AUTOSAVE_FILE = os.path.join(tmp, "autosave.solotrace")
        s = websession.Session(Board(80, 60, "x"))
        s.show_schematic = True
        s.load_board(demos.sketch_555())
        s.cmd("set_view", {"view": "schematic"})
        sc_ = s.state()["scene"]
        self.assertEqual(sc_["view"], "schematic")
        self.assertEqual(len(sc_["sch"]["symbols"]), 8)
        s.cmd("place_and_route", {})
        t0 = time.time()
        while time.time() - t0 < 180:
            s.state()
            if s.job is None:
                break
            time.sleep(0.3)
        self.assertEqual(s.view, "layout")
        self.assertEqual(s.board.unrouted_count(), 0)
        self.assertEqual(sc.parked(s.board), [])
        self.assertEqual([i for i in run_drc(s.board) if i.severity == "error"], [])
        self.assertTrue(s.undo)                                    # one Undo goes back a step

    def test_nothing_drawn_says_so(self):
        from solotrace.web import session as websession
        tmp = tempfile.mkdtemp()
        websession.CONFIG_DIR = tmp
        websession.CONFIG_FILE = os.path.join(tmp, "config.json")
        websession.AUTOSAVE_FILE = os.path.join(tmp, "autosave.solotrace")
        s = websession.Session(Board(80, 60, "x"))
        s.cmd("place_and_route", {})
        self.assertTrue(s.alerts)


class Commands(unittest.TestCase):
    def setUp(self):
        from solotrace.web import session as websession
        tmp = tempfile.mkdtemp()
        websession.CONFIG_DIR = tmp
        websession.CONFIG_FILE = os.path.join(tmp, "config.json")
        websession.AUTOSAVE_FILE = os.path.join(tmp, "autosave.solotrace")
        self.s = websession.Session(Board(80, 60, "x"))
        self.s.show_schematic = True
        self.s.cmd("set_view", {"view": "schematic"})

    def test_edit_commands_and_undo(self):
        s = self.s
        s.cmd("sch_add", {"pid": "R_0.25W_10.16", "x": 5, "y": 5})
        s.cmd("sch_add", {"pid": "R_0.25W_10.16", "x": 15, "y": 5})
        s.cmd("sch_wire", {"pts": [[9, 5], [15, 5]]})
        self.assertEqual(len(s.board.nets), 1)
        s.cmd("sch_label", {"x": 12, "y": 5, "net": "SIG", "kind": "net"})
        self.assertIn("SIG", s.board.nets)
        s.cmd("undo", {})
        self.assertNotIn("SIG", s.board.nets)
        s.cmd("undo", {})
        self.assertEqual(s.board.nets, {})
        s.cmd("redo", {})
        self.assertEqual(len(s.board.nets), 1)
        s.cmd("sch_select", {"kind": "wire", "index": 0})
        s.cmd("delete", {})
        self.assertEqual(s.board.nets, {})
        out = s.cmd("sch_label", {"x": 1, "y": 1, "net": "  ", "kind": "net"})
        self.assertTrue(out.get("error"))

    def test_panel_for_a_selected_symbol_and_a_transistor_pinout(self):
        s = self.s
        s.cmd("sch_add", {"pid": "TO92", "x": 5, "y": 5})
        panel = s.state()["panel"]
        self.assertEqual(panel[0]["t"], "head")
        s.cmd("pin_labels_preset", {"ref": "Q1", "value": "E B C"})
        sym = [q for q in s.state()["scene"]["sch"]["symbols"] if q["ref"] == "Q1"][0]
        self.assertEqual(sym["kind"], "npn")
        self.assertEqual(sym["variants"], ["npn", "pnp"])
        s.cmd("sch_variant", {"ref": "Q1", "value": "pnp"})
        sym = [q for q in s.state()["scene"]["sch"]["symbols"] if q["ref"] == "Q1"][0]
        self.assertEqual(sym["kind"], "pnp")


class HiddenByDefault(unittest.TestCase):
    def setUp(self):
        from solotrace.web import session as websession
        tmp = tempfile.mkdtemp()
        websession.CONFIG_DIR = tmp
        websession.CONFIG_FILE = os.path.join(tmp, "config.json")
        websession.AUTOSAVE_FILE = os.path.join(tmp, "autosave.solotrace")
        self.ws = websession
        self.s = websession.Session(Board(80, 60, "x"))

    def test_the_tab_is_off_until_the_setting_turns_it_on(self):
        s = self.s
        self.assertFalse(s.state()["scene"]["show_schematic"])
        s.cmd("set_view", {"view": "schematic"})
        self.assertEqual(s.view, "layout")                          # refused, with a hint
        self.assertIn("Schematic", s.status_text)
        s.cmd("show_schematic", {"value": True})
        self.assertTrue(s.state()["scene"]["show_schematic"])
        s.cmd("set_view", {"view": "schematic"})
        self.assertEqual(s.view, "schematic")
        s.cmd("show_schematic", {"value": False})                   # switching it off leaves the tab
        self.assertEqual(s.view, "layout")
        self.assertFalse(s.state()["scene"]["show_schematic"])

    def test_the_choice_is_remembered_and_a_new_session_reads_it(self):
        self.s.cmd("show_schematic", {"value": True})
        self.assertTrue(self.ws.Session(Board(80, 60, "y")).show_schematic)
        self.s.cmd("show_schematic", {"value": False})
        self.assertFalse(self.ws.Session(Board(80, 60, "y")).show_schematic)

    def test_a_drawing_is_kept_in_the_file_while_the_tab_is_off(self):
        name = [n for n in demos.DEMOS if n.startswith("Sketch")][0]
        self.s.load_demo(name)                         # the sketch example switches the tab on for itself
        self.assertTrue(self.s.show_schematic)
        self.s.cmd("show_schematic", {"value": False})
        d = self.s.board.to_dict()
        self.assertIn("schematic", d)

    def test_menu_and_page_know_about_the_setting(self):
        web = os.path.join(os.path.dirname(__file__), "..", "src", "solotrace", "web", "static")
        with open(os.path.join(web, "app.js"), encoding="utf-8") as fh:
            self.assertIn('cmd: "show_schematic"', fh.read())
        with open(os.path.join(web, "schematic.js"), encoding="utf-8") as fh:
            self.assertIn('$("views").hidden', fh.read())


class InChromium(unittest.TestCase):
    """The real page: draw with the mouse, then Place and route from sketch (only with Playwright)."""

    def test_draw_a_circuit_and_route_it(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright is not installed")
        from solotrace.web import session as websession
        from solotrace.web.server import make_server
        tmp = tempfile.mkdtemp()
        websession.CONFIG_DIR = tmp
        websession.CONFIG_FILE = os.path.join(tmp, "config.json")
        websession.save_config({"accepted": websession.__version__.split("-")[0].rsplit(".", 1)[0],
                                "show_schematic": True})
        session = websession.Session(Board(70, 50, "new"))
        srv = make_server(session, 0)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        try:
            with sync_playwright() as p:
                try:
                    b = p.chromium.launch(args=["--no-proxy-server"])
                except Exception as exc:          # noqa: BLE001
                    self.skipTest("no Chromium for Playwright: %s" % exc)
                pg = b.new_page(viewport={"width": 1280, "height": 840})
                errors = []
                pg.on("pageerror", lambda e: errors.append(str(e)))
                pg.goto("http://127.0.0.1:%d/" % port)
                pg.wait_for_timeout(1000)
                pg.click("button.view[data-view=schematic]")
                pg.wait_for_timeout(400)
                self.assertFalse(pg.evaluate("document.getElementById('sch').hidden"))
                self.assertTrue(pg.evaluate("document.getElementById('board').hidden"))
                pg.evaluate("() => { SV.scale = 20; SV.ox = 100; SV.oy = 100; schDraw(); }")

                def scr(x, y):
                    return pg.evaluate("([x, y]) => { const [a, b] = u2s(x, y); const r = sch.getBoundingClientRect(); return [r.left + a, r.top + b]; }", [x, y])

                def click(x, y):
                    a, c = scr(x, y)
                    pg.mouse.click(a, c)
                    pg.wait_for_timeout(200)
                pg.evaluate("() => api('arm', {pid: 'R_0.25W_10.16'})")
                pg.wait_for_timeout(300)
                click(5, 5)
                click(15, 5)
                pg.keyboard.press("Escape")
                pg.wait_for_timeout(200)
                pg.keyboard.press("w")
                click(9, 5)
                click(9, 8)
                click(15, 8)
                click(15, 5)
                pg.wait_for_timeout(300)
                self.assertEqual(len(session.board.nets), 1)
                pg.keyboard.press("p")
                click(5, 5)
                pg.keyboard.type("GND")
                pg.keyboard.press("Enter")
                pg.wait_for_timeout(300)
                click(19, 5)
                pg.keyboard.type("GND")
                pg.keyboard.press("Enter")
                pg.wait_for_timeout(300)
                self.assertEqual(sorted(session.board.nets["GND"].pins), ["R1.1", "R2.2"])
                pg.click("#panel button.accent")                 # Place and route from sketch
                for _ in range(300):
                    pg.wait_for_timeout(300)
                    if session.view == "layout" and session.job is None and session.board.unrouted_count() == 0 \
                            and session.board.traces:
                        break
                self.assertEqual(session.view, "layout")
                self.assertEqual(session.board.unrouted_count(), 0)
                self.assertEqual(errors, [])
                b.close()
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
