# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Part from a datasheet PDF: the PDF text reader, the package / pin-name guess, the saved part, the UIs.

The PDFs in tests/data are MOCK datasheets (tools/make_test_datasheets.py), not real ones."""
import base64
import contextlib
import io
import json
import os
import random
import tempfile
import unittest

import _path  # noqa: F401

from solotrace import datasheet, library, pdftext
from solotrace.board import Board
from solotrace.drc import run_drc
from solotrace.parts import PartDef

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def read(name):
    with open(os.path.join(DATA, name), "rb") as fh:
        return fh.read()


class PdfText(unittest.TestCase):
    def test_aes_against_fips197(self):
        pt = bytes.fromhex("00112233445566778899aabbccddeeff")
        for key, ct in ((bytes(range(16)), "69c4e0d86a7b0430d8cdb78070b4c55a"),
                        (bytes(range(32)), "8ea2b7ca516745bfeafc49904b496089")):
            rk = pdftext._expand(key)
            self.assertEqual(pdftext._aes_enc_block(rk, pt).hex(), ct)
            self.assertEqual(pdftext._aes_dec_block(rk, bytes.fromhex(ct)), pt)

    def test_words_and_positions(self):
        words, n, _t = pdftext.read_words(read("mock-dm555-timer.pdf"))
        self.assertEqual(n, 2)
        w = next(w for w in words if w.text == "DM555")
        self.assertGreater(w.size, 20)                  # the title is the big word
        one = next(w for w in words if w.text == "1" and w.page == 1)
        gnd = next(w for w in words if w.text == "GND" and w.page == 1)
        self.assertAlmostEqual(one.y, gnd.y, delta=0.5)  # pin number and name on one baseline in the sketch
        self.assertLess(one.x1, gnd.x)

    def test_embedded_font_with_tounicode_and_form(self):
        words, _n, _t = pdftext.read_words(read("mock-dmq358-opamp.pdf"))
        texts = {w.text for w in words}
        self.assertIn("1IN−", texts)                # Identity-H font, ToUnicode map, drawn inside a form
        self.assertIn("2OUT", texts)

    def test_empty_password_files_open(self):
        for f in ("mock-dm555-rc4.pdf", "mock-dm555-aes256.pdf"):
            words, _n, _t = pdftext.read_words(read(f))
            self.assertIn("THRES", {w.text for w in words}, f)

    def test_password_file_is_refused_politely(self):
        with self.assertRaises(pdftext.PdfError) as cm:
            pdftext.read_words(read("mock-dm555-password.pdf"))
        self.assertIn("password", str(cm.exception))

    def test_not_a_pdf(self):
        with self.assertRaises(pdftext.PdfError):
            pdftext.read_words(b"hello")

    def test_damaged_files_never_crash(self):
        random.seed(7)
        data = read("mock-dm555-rc4.pdf")
        for k in range(30):
            d = bytearray(data)
            if k % 2:
                d = d[:random.randint(10, len(d))]
            else:
                for _ in range(20):
                    d[random.randrange(len(d))] = random.randrange(256)
            try:
                datasheet.analyse(bytes(d))
            except pdftext.PdfError:
                pass


class Guess(unittest.TestCase):
    def check(self, f, key, labels, name):
        r = datasheet.analyse(read(f), f)
        self.assertEqual(r.best_key(), key, f)
        self.assertEqual(r.labels_text(key), labels, f)
        self.assertEqual(r.name, name)
        return r

    def test_dip8_timer(self):
        r = self.check("mock-dm555-timer.pdf", "DIP8_N", "GND TRIG OUT RESET CONT THRES DISCH VCC", "DM555")
        self.assertIn("SMD_SOIC8", [k for k, _ in r.footprint_choices()])
        self.assertIn("several packages", r.report())

    def test_ti_style_table_name_first(self):
        self.check("mock-dmq358-opamp.pdf", "DIP8_N", "1OUT 1IN- 1IN+ GND 2IN+ 2IN- 2OUT VCC", "DMQ358")

    def test_transistor_lists(self):
        self.check("mock-dmb139-transistor.pdf", "TO126_3", "E C B", "DMB139")
        self.check("mock-dmf540-mosfet.pdf", "TO220_3", "G D S", "DMF540")

    def test_encrypted_gives_the_same_answer(self):
        self.check("mock-dm555-aes256.pdf", "DIP8_N", "GND TRIG OUT RESET CONT THRES DISCH VCC", "DM555")
        self.check("mock-dm555-rc4.pdf", "DIP8_N", "GND TRIG OUT RESET CONT THRES DISCH VCC", "DM555")

    def test_scanned_pdf_says_so(self):
        r = datasheet.analyse(read("mock-scanned.pdf"), "mock-scanned.pdf")
        self.assertIsNone(r.best_key())
        self.assertIn("scanned", r.report())
        self.assertTrue(r.footprint_choices())          # the user can still pick one and type the names

    def test_packages_and_labels(self):
        found = datasheet.find_packages({1: "available in PDIP-14, SOIC-14 and a 40-pin PDIP (600 mil)"})
        keys = [e["key"] for e in found]
        self.assertIn("DIP14_N", keys)
        self.assertIn("SMD_SOIC14", keys)
        self.assertIn("DIP40_W", keys)
        self.assertEqual(datasheet.find_packages({1: "TO-220F"})[0]["key"], "TO220F_3")
        self.assertEqual(datasheet.find_packages({1: "TO-126"})[0]["key"], "TO126_3")
        self.assertEqual(datasheet.find_packages({1: "IPAK (TO-251)"})[0]["key"], "TO251_3")
        self.assertEqual(datasheet.footprint_for("DIP22_N").pads[-1].name, "22")       # made on the spot
        self.assertEqual(len(datasheet.footprint_for("SIP9").pads), 9)
        self.assertEqual(datasheet.clean_label("Collector"), "C")
        self.assertEqual(datasheet.clean_label("THRESHOLD"), "THR")
        self.assertEqual(datasheet.clean_label("1IN−"), "1IN-")


class SavedPart(unittest.TestCase):
    def test_make_part_round_trip_and_labels(self):
        p = datasheet.make_part("DIP8_N", "GND TRIG OUT RESET CONT THRES DISCH VCC", "DM555", "x.pdf")
        self.assertTrue(p.id.startswith("DS_DM555_DIP8_N"))
        self.assertEqual(library.default_pin_labels(p)["8"], "VCC")
        q = PartDef.from_dict(json.loads(json.dumps(p.to_dict())))
        self.assertEqual(q.labels, p.labels)
        self.assertEqual(library.pinout_presets(q)[0][0], "From the datasheet")
        b = Board(60, 60, "t")
        b.defs[q.id] = q
        b.add_part(q.id, 20, 30)
        self.assertEqual([i for i in run_drc(b) if i.severity == "error"], [])
        self.assertEqual(b.pin_labels_of(next(iter(b.parts)))["1"], "GND")
        dot = datasheet.make_part("TO126_3", "E . B", "T", "")
        self.assertEqual(dot.labels, {"1": "E", "3": "B"})


class Interfaces(unittest.TestCase):
    def setUp(self):
        from solotrace.web import api, session as websession
        self.api = api
        tmp = tempfile.mkdtemp()
        websession.CONFIG_DIR = tmp
        websession.CONFIG_FILE = os.path.join(tmp, "config.json")
        self._parts = library.user_part_dir
        library.user_part_dir = lambda: os.path.join(tmp, "parts")
        self.s = websession.Session(Board(80, 60, "web"))

    def tearDown(self):
        library.user_part_dir = self._parts

    def cmd(self, name, args):
        _c, data, _t, _n = self.api.handle(self.s, "POST", "/api/cmd", None, {"name": name, "args": args})
        return json.loads(data)["out"]

    def test_web_read_review_and_save(self):
        out = self.cmd("datasheet_read", {"b64": base64.b64encode(read("mock-dmb139-transistor.pdf")).decode(),
                                          "name": "mock-dmb139-transistor.pdf"})
        d = out["dialog"]
        vals = {f["k"]: f["value"] for f in d["fields"]}
        self.assertEqual((vals["fp"], vals["labels"], vals["name"]), ("TO126_3", "E C B", "DMB139"))
        rel = self.cmd("datasheet_relabel", {"key": "TO220_3"})
        self.assertEqual(rel["labels"], "E C B")
        self.assertFalse(self.cmd("save_datasheet_part", {"values": vals}).get("error"))
        pid = self.s.armed
        self.assertTrue(pid.startswith("DS_DMB139_TO126_3"))
        self.assertEqual(self.s.lib[pid].labels, {"1": "E", "2": "C", "3": "B"})
        self.assertTrue(os.listdir(library.user_part_dir()))

    def test_web_errors(self):
        out = self.cmd("datasheet_read", {"b64": base64.b64encode(read("mock-dm555-password.pdf")).decode(), "name": "p.pdf"})
        self.assertIn("password", out["error"])
        self.assertIn("dialog", self.cmd("dialog", {"name": "datasheet"}))

    def test_cli(self):
        from solotrace import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = cli.main(["datasheet", os.path.join(DATA, "mock-dmf540-mosfet.pdf")])
        self.assertEqual(rc, 0)
        self.assertIn("Pin labels: G D S", buf.getvalue())


class SmallPowerPackages(unittest.TestCase):
    def test_flat_packages(self):
        for pid, pitch in (("TO126_3", 2.54), ("TO220F_3", 2.54), ("TO251_3", 2.29)):
            d = library.BUILTIN[pid]
            self.assertEqual([p.name for p in d.pads], ["1", "2", "3"])
            self.assertAlmostEqual(d.pads[1].x - d.pads[0].x, pitch)
            self.assertEqual(library.form_factor(d)[1], "Small flat power (TO-126, IPAK, full-pack)")
        self.assertEqual(library.pinout_presets(library.BUILTIN["TO126_3"])[0][1], {"1": "E", "2": "C", "3": "B"})


if __name__ == "__main__":
    unittest.main()
