# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Traces follow a part when it is moved, turned or flipped (the rubber band)."""
import unittest

import _path  # noqa: F401

from solotrace import demos
from solotrace.board import Board, Trace
from solotrace.router import AutoRouter, RouteOptions


def square(b: Board) -> bool:
    for t in b.traces:
        for i in range(len(t.points) - 1):
            dx = abs(t.points[i + 1][0] - t.points[i][0])
            dy = abs(t.points[i + 1][1] - t.points[i][1])
            if dx > 1e-3 and dy > 1e-3 and abs(dx - dy) > 1e-3:
                return False
    return True


def two_resistors() -> Board:
    b = Board(60, 40, "t")
    b.add_part("R_0.25W_10.16", 10, 10, ref="R1")
    b.add_part("R_0.25W_10.16", 30, 10, ref="R2")
    b.connect("R1.2", "R2.1")
    a, c = b.pin_pos("R1.2"), b.pin_pos("R2.1")
    b.traces.append(Trace(b.net_of("R1.2").name, [a, c], [0.8], manual=True))
    return b


class Follow(unittest.TestCase):
    def test_a_trace_end_goes_with_its_pad(self):
        b = two_resistors()
        self.assertEqual(b.unrouted_count(), 0)
        b.move_part("R2", 30, 18)
        self.assertEqual(b.unrouted_count(), 0)
        self.assertEqual(b.traces[0].points[0], b.pin_pos("R1.2"))
        self.assertEqual(b.traces[0].points[-1], b.pin_pos("R2.1"))
        self.assertTrue(square(b))
        self.assertGreater(len(b.traces[0].points), 2)             # a corner was added

    def test_turning_and_flipping_keep_the_joint(self):
        b = two_resistors()
        for how in ("rotate", "flip", "mirror"):
            if how == "rotate":
                b.rotate_part("R2")
            elif how == "flip":
                b.flip_part("R2")
            else:
                b.mirror_part("R1")
            self.assertEqual(b.unrouted_count(), 0, how)
            self.assertTrue(square(b), how)

    def test_follow_can_be_switched_off(self):
        b = two_resistors()
        b.move_part("R2", 30, 18, follow=False)
        self.assertEqual(b.unrouted_count(), 1)

    def test_a_routed_board_stays_connected_whatever_moves(self):
        for name in ("power_oscillator", "logic_dip14"):
            b0 = getattr(demos, name)()
            AutoRouter(b0, RouteOptions(time_limit=30.0, algorithm=b0.settings.router)).route_all()
            self.assertEqual(b0.unrouted_count(), 0, name)
            for ref in list(b0.parts)[:5]:
                for how in ("move", "rot", "flip"):
                    b = b0.clone()
                    p = b.parts[ref]
                    if how == "move":
                        b.move_part(ref, p.x + 3.3, p.y - 2.1)
                    elif how == "rot":
                        b.rotate_part(ref)
                    else:
                        b.flip_part(ref)
                    self.assertEqual(b.unrouted_count(), 0, "%s %s %s" % (name, ref, how))
                    self.assertTrue(square(b), "%s %s %s" % (name, ref, how))


if __name__ == "__main__":
    unittest.main()


class Resize(unittest.TestCase):
    def test_growing_the_right_and_top_edges_moves_nothing(self):
        b = two_resistors()
        before = [list(t.points) for t in b.traces], {r: (p.x, p.y) for r, p in b.parts.items()}
        self.assertTrue(b.grow(right=10, top=5))
        self.assertEqual((b.width, b.height), (70, 45))
        self.assertEqual(before, ([list(t.points) for t in b.traces], {r: (p.x, p.y) for r, p in b.parts.items()}))

    def test_moving_the_left_edge_shifts_everything_together(self):
        b = two_resistors()
        a = b.parts["R1"].x
        self.assertTrue(b.grow(left=-6, bottom=-4))
        self.assertEqual((b.width, b.height), (54, 36))
        self.assertAlmostEqual(b.parts["R1"].x, a - 6)
        self.assertEqual(b.unrouted_count(), 0)
        self.assertEqual(b.traces[0].points[0], b.pin_pos("R1.2"))

    def test_size_stays_between_10_and_400_mm(self):
        b = two_resistors()
        b.grow(right=-1000)
        self.assertEqual(b.width, 10)
        b.grow(right=5000)
        self.assertEqual(b.width, 400)

    def test_dragging_a_board_edge_in_the_web_session(self):
        from solotrace.web import session as websession
        s = websession.Session(two_resistors())
        w = s.board.width
        s.cmd("press", {"x": w, "y": 20, "scale": 8})
        self.assertEqual(s.drag, {"board_resize": "r"})
        s.cmd("drag_to", {"x": w + 12.7, "y": 20})
        self.assertAlmostEqual(s.board.width, w + 12.7, delta=1.3)
        s.cmd("undo", {})
        self.assertEqual(s.board.width, w)
        s.cmd("press", {"x": w, "y": 0, "scale": 8})            # the corner
        self.assertEqual(s.drag, {"board_resize": "rb"})


class GroundFill(unittest.TestCase):
    def test_the_fill_does_not_need_deadbug_pads_and_keeps_traces(self):
        from solotrace.web import session as websession
        b = two_resistors()
        s = websession.Session(b)
        styles = {r: (p.style, dict(p.pad_styles)) for r, p in b.parts.items()}
        n = len(b.traces)
        s.cmd("toggle_islands", {})
        self.assertEqual(s.alerts, [])                          # no deadbug question
        self.assertTrue(s.board.settings.island_mode)
        self.assertEqual({r: (p.style, dict(p.pad_styles)) for r, p in s.board.parts.items()}, styles)
        self.assertEqual(len(s.board.traces), n)
        dlg = s.dialog("islands") if hasattr(s, "dialog") else None
        if dlg:
            self.assertFalse(next(f for f in dlg["fields"] if f["k"] == "dead")["value"])


class DeleteAndStraighten(unittest.TestCase):
    def test_deleting_an_unrelated_part_keeps_other_routes(self):
        b = demos.flasher_555()
        AutoRouter(b, RouteOptions(time_limit=8)).route_all()
        b.add_part("R_0.25W_10.16", 5, 5, ref="R99")           # unused part, on no net
        n = len(b.traces)
        self.assertGreater(n, 0)
        b.remove_part("R99")
        self.assertEqual(len(b.traces), n)

    def test_deleting_a_part_clears_only_its_nets(self):
        b = Board(80, 40, "t")
        for r, x in (("R1", 10), ("R2", 30), ("R3", 50), ("R4", 70)):
            b.add_part("R_0.25W_10.16", x, 10, ref=r)
        b.connect("R1.2", "R2.1")
        b.connect("R3.2", "R4.1")
        for pa, pb in (("R1.2", "R2.1"), ("R3.2", "R4.1")):
            b.traces.append(Trace(b.net_of(pa).name, [b.pin_pos(pa), b.pin_pos(pb)], [0.8]))
        other = b.net_of("R3.2").name
        b.remove_part("R1")
        self.assertEqual([t.net for t in b.traces], [other])

    def test_a_zigzag_is_straightened(self):
        from solotrace.tidy import tidy_trace
        b = Board(60, 40, "t")
        b.add_part("R_0.25W_10.16", 10, 20, ref="R1")
        b.add_part("R_0.25W_10.16", 40, 20, ref="R2")
        b.connect("R1.2", "R2.1")
        a, c = b.pin_pos("R1.2"), b.pin_pos("R2.1")
        net = b.net_of("R1.2").name
        t = Trace(net, [a, (a[0] + 3, a[1]), (a[0] + 5, a[1] + 2), (a[0] + 9, a[1] + 2),
                        (a[0] + 11, a[1]), c], [0.8] * 5)
        b.traces.append(t)
        tidy_trace(b, t)
        self.assertEqual(len(t.points), 2)
        self.assertTrue(square(b))
        self.assertEqual(b.unrouted_count(), 0)


class RipupBlockers(unittest.TestCase):
    def test_ripup_blockers(self):
        b = demos.random_board(10, 3)
        b.settings.allow_jumpers = False
        r = AutoRouter(b, RouteOptions(time_limit=10, attempts=1)).route_all()
        if "S5" not in r.failed_nets:
            self.skipTest("router result changed; S5 no longer fails")
        before = b.unrouted_count()
        r2 = AutoRouter(b, RouteOptions(time_limit=20, attempts=1)).route_nets(["S5"])
        self.assertNotIn("S5", r2.failed_nets)
        self.assertLess(b.unrouted_count(), before)
