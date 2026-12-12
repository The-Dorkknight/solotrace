# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Solder-jumper pads: default open, default closed and the 3-pad 'pick a side'."""
import unittest

import _path  # noqa: F401

from solotrace import library
from solotrace.board import Board
from solotrace.drc import run_drc
from solotrace.router import AutoRouter, RouteOptions

IDS = ["SJ2_OPEN", "SJ2_CLOSED", "SJ3_OPEN", "SJ3_12", "SJ3_23", "SJ3_CLOSED"]


class JumperPads(unittest.TestCase):
    def test_all_variants_exist_and_are_listed_together(self):
        for pid in IDS:
            d = library.BUILTIN[pid]
            self.assertEqual(library.form_factor(d), ("Board bits", "Solder jumpers"))
            self.assertTrue(all(p.drill == 0.0 for p in d.pads), pid)        # flat copper, no holes

    def test_open_is_two_separate_nets_closed_is_one(self):
        b = Board(40, 20, "t")
        b.add_part("SJ2_OPEN", 10, 10, ref="SJ1")
        b.add_part("SJ2_CLOSED", 10, 5, ref="SJ2")
        self.assertIsNone(b.net_of("SJ1.1"))
        self.assertEqual(b.net_of("SJ2.1").name, b.net_of("SJ2.2").name)

    def test_three_pad_pick_a_side(self):
        b = Board(40, 20, "t")
        b.add_part("SJ3_12", 10, 10, ref="SJ1")
        self.assertEqual(b.net_of("SJ1.1").name, b.net_of("SJ1.2").name)
        self.assertIsNone(b.net_of("SJ1.3"))

    def test_gap_keeps_the_clearance_and_drc_is_clean(self):
        b = Board(60, 40, "t")
        for k, pid in enumerate(IDS):
            b.add_part(pid, 10, 5 + 6 * k)
        self.assertEqual([str(i) for i in run_drc(b)], [])
        self.assertGreaterEqual(library.SJ_GAP, b.settings.clearance)

    def test_closed_pair_has_its_neck_copper(self):
        b = Board(40, 20, "t")
        b.add_part("SJ2_CLOSED", 10, 10, ref="SJ1")
        necks = [s for s in b.copper() if s.kind == "cap" and abs(s.r - library.SJ_NECK / 2) < 1e-9]
        self.assertTrue(necks)
        b2 = Board(40, 20, "t")
        b2.add_part("SJ2_OPEN", 10, 10, ref="SJ1")
        self.assertFalse([s for s in b2.copper() if s.kind == "cap"])

    def test_routes_through_a_closed_pair_and_is_not_in_the_bom(self):
        from solotrace.render import bom_rows
        b = Board(50, 30, "t")
        b.add_part("SJ3_12", 20, 15, ref="SJ1")
        b.add_part("R_0.25W_10.16", 5, 5, ref="R1")
        b.add_part("R_0.25W_10.16", 5, 25, ref="R2")
        b.connect("R1.2", "SJ1.1")
        b.connect("R2.2", "SJ1.2")
        r = AutoRouter(b, RouteOptions(time_limit=8, attempts=1)).route_all()
        self.assertEqual(r.failed_nets, [])
        self.assertEqual(b.unrouted_count(), 0)
        self.assertFalse([row for row in bom_rows(b) if "jumper" in " ".join(row).lower()])


if __name__ == "__main__":
    unittest.main()
