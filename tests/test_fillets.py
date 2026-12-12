# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Filleted pads (teardrops) and the laser drill-centre dot."""
import unittest

import _path  # noqa: F401

from solotrace import demos
from solotrace.board import Board, Trace
from solotrace.drc import run_drc
from solotrace.laser import LaserOptions, generate


def fillets(b):
    return [s for s in b.copper() if s.tag and s.tag[0] == "fillet"]


def pair() -> Board:
    b = Board(60, 40, "t")
    b.add_part("R_0.25W_10.16", 10, 20, ref="R1")
    b.add_part("R_0.25W_10.16", 30, 20, ref="R2")
    b.connect("R1.2", "R2.1")
    a, c = b.pin_pos("R1.2"), b.pin_pos("R2.1")
    b.traces.append(Trace(b.net_of("R1.2").name, [a, c], [0.6]))
    b.touch()
    return b


class Fillets(unittest.TestCase):
    def test_on_by_default_one_per_pad_end(self):
        b = pair()
        self.assertTrue(b.settings.fillets)
        f = fillets(b)
        self.assertEqual(len(f), 2)
        self.assertTrue(all(s.net == b.traces[0].net for s in f))

    def test_switch_off(self):
        b = pair()
        b.settings.fillets = False
        b.touch()
        self.assertEqual(fillets(b), [])

    def test_never_breaks_clearance(self):
        for make in (demos.flasher_555, demos.xiao_logger):
            b = make()
            from solotrace.router import AutoRouter, RouteOptions
            AutoRouter(b, RouteOptions(time_limit=8, attempts=1)).route_all()
            n_on = len(run_drc(b))
            self.assertTrue(fillets(b))
            b.settings.fillets = False
            b.touch()
            self.assertEqual(n_on, len(run_drc(b)), make.__name__)

    def test_saved_in_the_file(self):
        b = pair()
        b.settings.fillets = False
        b2 = Board.from_dict(b.to_dict())
        self.assertFalse(b2.settings.fillets)
        d = b.to_dict()
        d["settings"].pop("fillets")
        self.assertTrue(Board.from_dict(d).settings.fillets)      # older files get them


class DrillDot(unittest.TestCase):
    def test_default_dot_is_small(self):
        self.assertAlmostEqual(LaserOptions().dot_dia, 0.2)
        self.assertAlmostEqual(LaserOptions.from_dict({"dot_dia": 0.3}).dot_dia, 0.2)      # old default moved
        self.assertAlmostEqual(LaserOptions.from_dict({"dot_dia": 0.5}).dot_dia, 0.5)      # a choice is kept

    def test_dot_still_burns(self):
        b = pair()
        x, y, _d = b.drills()[0]
        j = generate(b, LaserOptions(), "t")
        hits = [s for s in j.segments if abs(s[1] - y) < 0.2 and s[0] <= x <= s[2] and s[2] - s[0] < 0.5]
        self.assertGreaterEqual(len(hits), 2)
