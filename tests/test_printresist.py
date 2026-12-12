# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""The very experimental 3D-printed etch resist export. Its safety checks are the point."""
import re
import unittest

import _path  # noqa: F401

from solotrace import demos
from solotrace.printresist import PrintResistError, PrintResistOptions, generate, validate


def ok(**kw):
    return PrintResistOptions(acknowledge=True, **kw)


class SafetyChecks(unittest.TestCase):
    def setUp(self):
        self.b = demos.flasher_555()

    def test_nothing_is_made_without_the_box_ticked(self):
        with self.assertRaises(PrintResistError):
            generate(self.b, PrintResistOptions())

    def test_the_nozzle_never_goes_into_the_board(self):
        for off in (-0.3, -0.2, -1.0):
            self.assertTrue(validate(self.b, ok(z_offset=off)), off)
        j = generate(self.b, ok(board_thickness=2.4, z_offset=0.1))
        zs = [float(z) for z in re.findall(r"^G1 Z([\d.]+)", j.gcode, re.M)]
        self.assertGreaterEqual(min(zs), 2.4 + 0.2 + 0.1 - 1e-6)       # board + layer + offset, never lower

    def test_a_squash_of_up_to_the_limit_is_allowed(self):
        self.assertEqual(validate(self.b, ok(z_offset=-0.1)), [])

    def test_silly_numbers_are_refused(self):
        for kw in (dict(board_thickness=0.0), dict(layer_height=0.5), dict(hotend=500.0), dict(line_width=0.1),
                   dict(origin_x=500.0), dict(filament_dia=0.5)):
            self.assertTrue(validate(self.b, ok(**kw)), kw)

    def test_the_gcode_carries_the_warning_and_the_height_sum(self):
        g = generate(self.b, ok()).gcode
        self.assertIn("KILL YOUR PRINT HEAD AND BED", g)
        self.assertIn("1.600 + 0.200 + 0.000 = 1.800", g)


class Output(unittest.TestCase):
    def test_prints_only_over_the_board_and_extrudes_sensibly(self):
        b = demos.flasher_555()
        o = ok(origin_x=20.0, origin_y=30.0)
        j = generate(b, o)
        self.assertGreater(j.print_length, 50)
        xs, ys = [], []
        for m in re.finditer(r"^G1 X([\d.]+) Y([\d.]+) E([\d.]+)", j.gcode, re.M):
            x, y, e = float(m.group(1)), float(m.group(2)), float(m.group(3))
            xs.append(x)
            ys.append(y)
        self.assertGreaterEqual(min(xs), 20.0)
        self.assertLessEqual(max(xs), 20.0 + b.width)
        self.assertGreaterEqual(min(ys), 30.0)
        self.assertLessEqual(max(ys), 30.0 + b.height)
        self.assertAlmostEqual(j.filament, j.print_length * o.e_per_mm, places=3)
        self.assertIn("M83", j.gcode)

    def test_hole_centres_stay_open(self):
        b = demos.flasher_555()
        j = generate(b, ok(hole_dia=0.6, mirror=False))
        x, y, _d = b.drills()[0]
        covered = [s for s in j.segments if abs(s[1] - y) < 0.29 and s[0] < x - 0.01 and s[2] > x + 0.01]
        self.assertEqual(covered, [])

    def test_routed_ground_fill_board_makes_gcode(self):
        b = demos.rf_oscillator()
        j = generate(b, ok())
        self.assertGreater(j.lines, 20)
        self.assertGreater(j.seconds, 0)


class WebSession(unittest.TestCase):
    def test_dialog_and_job(self):
        from solotrace.web.session import Session
        s = Session()
        d = s.cmd("dialog", {"name": "printresist"})["dialog"]
        self.assertTrue(d["printresist"] and d["fields"][0]["k"] == "acknowledge" and d["fields"][0]["value"] is False)
        job, o, probs = s.resist_job({})
        self.assertIsNone(job)                 # not acknowledged
        self.assertTrue(probs)
        job, o, probs = s.resist_job({"acknowledge": True})
        self.assertEqual(probs, [])
        self.assertTrue(job.gcode)
        self.assertFalse(s.resist_options().acknowledge)       # never remembered


if __name__ == "__main__":
    unittest.main()
