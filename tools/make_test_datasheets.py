# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
# WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
"""Make the small MOCK datasheets in tests/data/ used to test "Part from datasheet PDF".

They are NOT real datasheets: invented part numbers (DM555, DMQ358, DMB139, DMF540), laid out the way
real datasheets usually are (a package sketch with pin numbers and names, a pin table, an electrical
table full of other numbers). Needs ReportLab (``pip install reportlab``); the app itself does not.

    python3 tools/make_test_datasheets.py
"""
import os

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests", "data")
W, H = A4
MOCK = "MOCK DATASHEET made for SoloTrace's tests - not a real product"


def head(c, title, sub):
    c.setFont("Helvetica-Bold", 26)
    c.drawString(50, H - 70, title)
    c.setFont("Helvetica", 11)
    c.drawString(50, H - 90, sub)
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(50, 30, MOCK)


def dip_sketch(c, x, y, left, right, font="Helvetica", size=8, caption="(TOP VIEW)"):
    """Package box, numbers outside, names inside. left: pins 1..n/2 top-down; right: n..n/2+1 top-down."""
    n = len(left)
    h = 16 * n + 8
    c.rect(x, y - h, 90, h)
    c.circle(x + 45, y, 6)
    c.setFont(font, size)
    for k in range(n):
        yy = y - 14 - 16 * k
        c.line(x - 14, yy + 3, x, yy + 3)
        c.line(x + 90, yy + 3, x + 104, yy + 3)
        c.drawRightString(x - 16, yy, str(k + 1))
        c.drawString(x + 4, yy, left[k])
        c.drawString(x + 108, yy, str(2 * n - k))
        c.drawRightString(x + 86, yy, right[k])
    c.setFont("Helvetica", 8)
    c.drawString(x + 10, y - h - 14, caption)


def ne555():
    c = canvas.Canvas(os.path.join(OUT, "mock-dm555-timer.pdf"), pagesize=A4)
    c.setTitle("DM555 mock datasheet")
    head(c, "DM555", "Precision timer - PDIP-8 and SOIC-8 packages")
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, H - 140, "Pin configuration")
    c.setFont("Helvetica", 9)
    c.drawString(50, H - 155, "P (PDIP-8) or D (SOIC-8) package")
    dip_sketch(c, 90, H - 170, ["GND", "TRIG", "OUT", "RESET"], ["VCC", "DISCH", "THRES", "CONT"])
    c.setFont("Helvetica", 9)
    y = H - 330
    c.drawString(50, y, "The DM555 can run from 4.5 V to 16 V and drive 200 mA from pin 3. See Figure 5.")
    c.showPage()
    head(c, "DM555", "Pin functions")
    c.setFont("Helvetica-Bold", 9)
    y = H - 140
    for x, t in ((50, "Pin No."), (110, "Name"), (180, "Function")):
        c.drawString(x, y, t)
    c.setFont("Helvetica", 9)
    rows = [("1", "GND", "Ground reference"), ("2", "TRIG", "Trigger input, starts the timing cycle"),
            ("3", "OUT", "Output"), ("4", "RESET", "Reset, active low"), ("5", "CONT", "Control voltage"),
            ("6", "THRES", "Threshold input"), ("7", "DISCH", "Discharge"), ("8", "VCC", "Supply voltage, 4.5 V to 16 V")]
    for k, (a, b, d) in enumerate(rows):
        yy = y - 16 * (k + 1)
        c.drawString(60, yy, a)
        c.drawString(110, yy, b)
        c.drawString(180, yy, d)
    c.setFont("Helvetica-Bold", 9)
    y = H - 330
    c.drawString(50, y, "Electrical characteristics, VCC = 5 V, TA = 25 C")
    c.setFont("Helvetica", 9)
    for k, row in enumerate([("Supply current", "3", "6", "mA"), ("Trigger voltage", "1.67", "2", "V"),
                             ("Output low", "0.1", "0.25", "V"), ("Timing error", "1", "3", "%")]):
        yy = y - 16 * (k + 1)
        c.drawString(50, yy, row[0])
        for j, v in enumerate(row[1:]):
            c.drawString(200 + 60 * j, yy, v)
    c.showPage()
    c.save()


def opamp():
    """TI style: an embedded TrueType font (Identity-H + ToUnicode), NAME / NO. / I/O columns, unicode minus,
    the package sketch inside a Form XObject, and a second package (SOT-23-5) with other pin numbers."""
    pdfmetrics.registerFont(TTFont("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    c = canvas.Canvas(os.path.join(OUT, "mock-dmq358-opamp.pdf"), pagesize=A4)
    head(c, "DMQ358", "Dual operational amplifier, PDIP-8, SOIC-8 and (single) SOT-23-5")
    c.beginForm("pins")
    dip_sketch(c, 90, H - 170, ["1OUT", "1IN−", "1IN+", "GND"], ["VCC", "2OUT", "2IN−", "2IN+"],
               font="DejaVu", caption="D, P PACKAGE (TOP VIEW)")
    c.endForm()
    c.doForm("pins")
    c.showPage()
    head(c, "DMQ358", "Pin functions")
    c.setFont("DejaVu", 9)
    y = H - 140
    for x, t in ((50, "NAME"), (110, "D, P"), (150, "DBV"), (190, "I/O"), (230, "DESCRIPTION")):
        c.drawString(x, y, t)
    rows = [("1OUT", "1", "—", "O", "Output 1"), ("1IN−", "2", "—", "I", "Inverting input 1"),
            ("1IN+", "3", "—", "I", "Noninverting input 1"), ("GND", "4", "2", "—", "Ground"),
            ("2IN+", "5", "—", "I", "Noninverting input 2"), ("2IN−", "6", "—", "I", "Inverting input 2"),
            ("2OUT", "7", "—", "O", "Output 2"), ("VCC", "8", "5", "—", "Supply")]
    for k, r in enumerate(rows):
        yy = y - 16 * (k + 1)
        for x, t in zip((50, 112, 152, 190, 230), r):
            c.drawString(x, yy, t)
    c.showPage()
    c.save()


def bd139():
    c = canvas.Canvas(os.path.join(OUT, "mock-dmb139-transistor.pdf"), pagesize=A4)
    head(c, "DMB139", "NPN medium power transistor in a TO-126 (SOT-32) package")
    c.setFont("Helvetica", 9)
    x0, y0 = 120, H - 260
    c.rect(x0, y0, 60, 70)
    for k in range(3):
        x = x0 + 12 + 18 * k
        c.line(x, y0, x, y0 - 30)
        c.drawCentredString(x, y0 - 42, str(k + 1))
        c.drawCentredString(x, y0 - 56, "ECB"[k])
    c.drawString(250, y0 + 30, "1. Emitter   2. Collector   3. Base")
    c.drawString(250, y0 + 10, "Collector is connected to the metal mounting surface.")
    c.showPage()
    c.save()


def mosfet():
    c = canvas.Canvas(os.path.join(OUT, "mock-dmf540-mosfet.pdf"), pagesize=A4)
    head(c, "DMF540", "N-channel power MOSFET, TO-220AB")
    c.setFont("Helvetica-Bold", 9)
    y = H - 140
    c.drawString(50, y, "PIN")
    c.drawString(90, y, "DESCRIPTION")
    c.setFont("Helvetica", 9)
    for k, t in enumerate(("Gate", "Drain", "Source")):
        c.drawString(55, y - 16 * (k + 1), str(k + 1))
        c.drawString(90, y - 16 * (k + 1), t)
    c.drawString(50, y - 90, "VDS = 100 V, ID = 33 A, RDS(on) = 44 mOhm at VGS = 10 V")
    c.showPage()
    c.save()


def scanned():
    """A page that is only a picture: the reader must say so."""
    from reportlab.lib.utils import ImageReader
    import io
    import struct
    import zlib
    w, h = 40, 20
    raw = b"".join(b"\0" + bytes([(x * 7 + y * 3) & 255 for x in range(w)]) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    c = canvas.Canvas(os.path.join(OUT, "mock-scanned.pdf"), pagesize=A4)
    c.drawImage(ImageReader(io.BytesIO(png)), 50, 300, 400, 200)
    c.showPage()
    c.save()


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    ne555()
    opamp()
    bd139()
    mosfet()
    scanned()
    for f in sorted(os.listdir(OUT)):
        print(f, os.path.getsize(os.path.join(OUT, f)), "bytes")
