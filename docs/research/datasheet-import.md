# Part from a datasheet PDF

Added in 0.11.0-wip. Code: `src/solotrace/pdftext.py` (reading the PDF), `src/solotrace/datasheet.py` (the guess),
the dialog in `dialogs.py` (desktop) and `web/session.py` + `web/static/app.js` (web UI), `cli.py datasheet`.
Tests: `tests/test_datasheet.py`, one step in `tests/test_gui.py` and one in `tests/test_web_app.py`.

**Status in one line:** it works on mock datasheets made in the usual layouts and does not crash on the 49 general
PDFs and the 320 damaged copies it was tried on. **It has not been tried on a single real maker's datasheet**, because
the build machine cannot download any (see "What was tested").

## The idea

Matthew asked whether a datasheet PDF could be fed in and a component generated with pin labels from the component
sketch. In nearly every modern datasheet the package sketch ("pin configuration, top view") is vector drawing with
**real text** on it: the pin numbers and pin names are words with a position on the page, not pixels. So the sketch
can be read without looking at a picture, just from where the words sit. The same datasheet nearly always also has a
pin table (number, name, I/O, description), and the package name (PDIP-8, TO-220...) appears in the title, the
ordering table and the package drawings.

So the plan is: read every word with its position and size, guess the package from its name, read the pin names
from the tables and the sketches, let them vote, and show the result to the person for checking. Nothing is saved
without a click.

## Reading the PDF (pdftext.py)

Plain Python, no add-ons, because SoloTrace is stdlib-only and must also run inside the browser (Pyodide). The pieces,
with the part of the PDF specification (ISO 32000-1) they follow:

| Piece | What it does |
| --- | --- |
| Object scan | Finds every `n g obj` in the file instead of trusting the cross-reference table, so damaged or oddly saved files still give text. Streams are skipped over by their `/Length` (or the next `endstream`). Object streams (`/Type /ObjStm`, PDF 1.5+) are opened when needed. |
| Filters | FlateDecode (zlib, with a fallback for damaged data), LZW, ASCII85, ASCIIHex, RunLength, PNG predictors. Picture filters (DCT, JPX, CCITT, JBIG2) are not decoded: there is no text in them. |
| Security | Standard security handler with an **empty user password** only: RC4 40 / 128 bit (R2 to R4), AES-128 (V4, AESV2), AES-256 (V5, R5 and R6). The user password is checked (algorithms 4, 5 and 2.A/2.B); a file that really needs a password gets a clear message. AES is checked against the FIPS-197 test vectors. |
| Pages | The page tree with inherited resources; if there is none, every `/Type /Page` object in file order. |
| Content | The text and graphics state operators that move text (`q Q cm BT Tf Tc Tw Tz TL Ts Td TD Tm T* Tj TJ ' "`), forms drawn with `Do` (8 levels deep), inline images skipped. A limit of 3 million operators per page stops runaway files. |
| Fonts | Simple fonts (WinAnsi, MacRoman, `/Differences` with glyph names, Type 3 with its font matrix) and Type 0 / CID fonts (Identity-H, codespace ranges, `/W` widths), with `ToUnicode` maps (`bfchar`, `bfrange` with arrays) used first. Widths matter: they decide where each letter ends and so where one word stops. |
| Words | Letters are joined into words along their own direction; a new word starts at a space, a gap over 0.25 em, a jump, or a size change. Each word keeps its page, position, size and whether it is upright. |

Only the first 40 pages are read; pin tables and sketches are near the front. A progress line ("page 3 of 40") keeps
slow PCs from looking hung.

## The guess (datasheet.py)

**Package.** Regular expressions find names such as `PDIP-8`, `DIP14`, `8-pin PDIP`, `SOIC-16`, `SIP-9`, `TO-220`,
`TO-220F` / `FullPAK`, `TO-126` / `SOT-32`, `TO-92`, `TO-247` / `TO-3P`, `TO-251` / `IPAK`, `TO-252` / `DPAK`,
`TO-263` / `D2PAK`, `SOT-223`, `SOT-23-5`, `SOT-23-6`, `SOT-23`. Each is mapped to a footprint in the library; DIPs
not in the library (DIP-22, DIP-32...) and single-row SIPs are made to measure. A DIP of 32 pins or more, or of 24 or
more when the datasheet says 600 mil, is taken as wide (15.24 mm). The most mentioned package comes first; the list
also offers every library footprint with the same pin count, so the person can pick another.

**Pin names.** Three kinds of evidence, each giving a set {pin number: name}:

1. *Pin tables:* a line starting with a pin number and a name (`1 GND Ground`) or with a name and a number
   (TI style `1IN- 2 I Inverting input`; the first number column is used). A run of such lines is one table.
2. *Inline lists:* `1. Base 2. Collector 3. Emitter`, `1 = G, 2 = D, 3 = S`.
3. *Sketches:* every small pin number on a page takes the nearest name on the same baseline (within 6 em) or just
   above or below it (transistor drawings with `E C B` under `1 2 3`); each name is used once, nearest first.

A "name" is a short token with a capital letter or digit pattern (`VCC`, `1IN+`, `PB0`, `nRESET`, `Gate`); common
words (`The`, `Pin`, `Figure`, units like `V` or `mA`) are left out. Unicode minus and dashes become `-`.

**Vote.** For a package with N pins every candidate is scored: pins inside 1..N count, pins outside count against
it, a table gets a small bonus (sketch pages also carry stray numbers). The best candidate gives the names; missing
pins are filled by a weighted vote of the others. The report says which page and kind won and how many names at
least two places agree on.

**Labels** go on the board next to the pads, so they are shortened: `Base` B, `Collector` C, `Emitter` E, `Gate` G,
`Drain` D, `Source` S, `Anode` A, `Cathode` K, `Ground` GND, `Input` IN, `Output` OUT, `Trigger` TRIG, `Threshold`
THR, `Discharge` DIS, `Control` CTRL..., and anything else is cut to 6 characters.

**The part** is a copy of the chosen footprint with a new id (`DS_<NAME>_<FOOTPRINT>`), the name, a note saying it
came from a datasheet, and `labels` (new in `PartDef`, saved in the part's `.json`). `library.default_pin_labels`
uses them, and *Pin labels* lists them first as *From the datasheet*.

## What was tested

| Test | Result |
| --- | --- |
| Five **mock datasheets** made with ReportLab (`tools/make_test_datasheets.py`, invented part numbers): a 555-style timer (sketch + table + electrical table), a dual op-amp in TI style (embedded TrueType font with Identity-H and ToUnicode, the sketch inside a form, NAME / NO. columns for two packages, Unicode minus), a TO-126 transistor (`1 2 3` over `E C B` and an inline list), a TO-220 MOSFET (a PIN / DESCRIPTION table with Gate, Drain, Source), and a picture-only page | All right: DIP8_N + GND TRIG OUT RESET CONT THRES DISCH VCC; DIP8_N + 1OUT 1IN- 1IN+ GND 2IN+ 2IN- 2OUT VCC; TO126_3 + E C B; TO220_3 + G D S; the picture-only page reports "probably scanned" |
| The timer mock saved with qpdf as RC4-128, AES-256 + object streams, and with a real password | Same answer for the first two; the third is refused with the "needs a password" message |
| 38 sample PDFs from the py-pdf project (LibreOffice, pdfLaTeX, Google Docs, ReportLab, PDFKit, PyMuPDF, ImageMagick, PDF/A, Arabic, rotated, forms...) and 9 TeX font manuals, compared with `pdftotext` (Poppler) | No crash; on the files with Latin text 82 to 100 % of `pdftotext`'s words found (the 82 % is a 117-page pdfLaTeX book with ligatures). The slowest file took 0.9 s |
| 320 damaged copies (cut short or with random bytes changed) | No crash: either text or a clear PdfError |
| The web UI in headless Chromium (local server and the Pyodide version) and the desktop dialog under Xvfb | Read, review, change footprint (labels read again), save, place: the placed part shows its labels |

**Not tested:** a single real maker's datasheet. The build machine's network blocks ti.com, st.com, onsemi.com,
microchip.com, the Adafruit CDN and the datasheet sites, and no GitHub repository with datasheet PDFs could be found
there. Real datasheets have layouts the mocks do not: pin tables that span pages, names split over two lines,
QFN / BGA ball maps, pin numbers inside the package outline, Type 1 fonts without a ToUnicode map, sketches drawn as
outlines of letters (no text at all, as some older datasheets are). Expect misses; the dialog is built so the
person can always correct the result. Not timed on a 7th-gen i3 or in Firefox / Safari.

## Not done

- Reading pictures (scanned datasheets): would need OCR, too heavy for the target PCs and the browser.
- Reading the package dimensions from the mechanical drawing: the footprint is chosen by package name.
- Packages that are not in the parts list: QFN, QFP, TSSOP, MSOP, TO-220-5 / -7, SIL relays, connectors.
- Choosing the right number column when a table lists several packages (the first is used); the report warns when
  the datasheet names more than one package.
- Mapping a footprint's pad order when it is not 1..N (e.g. a module): datasheet parts are always numbered 1..N.
- The custom-footprint text editor does not keep `labels` when it re-saves a part.

## Ideas

- Remember corrections: if the person changes a name, offer to report the datasheet (link + what was wrong) in an
  issue so the rules can learn from it.
- Read the `ordering information` table to tell which package suffix is which (P = PDIP, D = SOIC...).
- Show a small drawing of the chosen footprint with the labels in the dialog, next to the text.

## Sources

- ISO 32000-1:2008 (PDF 1.7), sections 7 (syntax, filters, object streams, encryption), 8.3 to 8.4 (coordinates,
  graphics state), 9 (text and fonts) and Adobe's PDF 2.0 extension for AES-256 (R6, algorithm 2.B).
- FIPS-197, Advanced Encryption Standard (the test vectors in appendix C).
- py-pdf sample files: https://github.com/py-pdf/sample-files
- KiCad footprint library (`Package_TO_SOT_THT`: TO-126-3_Vertical, TO-220F-3_Vertical, TO-251-3_Vertical):
  https://github.com/KiCad/kicad-footprints
