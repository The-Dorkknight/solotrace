# Third-party notes

The PolyForm Noncommercial licence in `LICENSE.md` covers only the code and documents written for SoloTrace. Everything below keeps its own licence and belongs to its own owners.

**No affiliation.** SoloTrace is an independent hobby project. It is not made, approved or supported by Elegoo, KiCad, Abacom, JLCPCB or anyone else named here. Product and project names are used only to say what the software works with.

## What SoloTrace uses

| Item | How it is used | Licence |
| --- | --- | --- |
| Python (and tkinter for the optional desktop window) | Runs the program; the program needs nothing else | Python Software Foundation licence ([python.org/psf/license](https://docs.python.org/3/license.html)) |
| [Pyodide](https://pyodide.org) 0.29.5 | Only the in-browser version (`docs/app/`): the page loads it from the jsDelivr CDN (`cdn.jsdelivr.net/npm/pyodide@0.29.5/`) to run SoloTrace's Python in the browser. Not bundled in the repository | Mozilla Public License 2.0 ([licence](https://github.com/pyodide/pyodide/blob/main/LICENSE)); the CPython and other packages inside it keep their own licences |
| [gerbonara](https://pypi.org/project/gerbonara/) | Optional, tests only: one test re-reads the exported Gerber and drill files. Not bundled, not needed to run the app | See the project page |
| [Pillow](https://pypi.org/project/pillow/) | Optional, development only: `tools/make_icons.py` draws the icon set. Not bundled | See the project page |
| Chromium + Playwright, ImageMagick | Only used while making the README screenshots and the Pages site check; not part of the project | Their own licences |

## File formats and machines

- **Gerber RS-274X, Excellon** are open industry formats; SoloTrace writes them from the published format descriptions.
- **KiCad `.kicad_mod`** footprint files can be imported. Only the text format is read; no KiCad code or library is included. Footprint libraries you import keep the licence they were published under: check it before sharing boards that embed them.
- **PDF** files are read by SoloTrace's own code, written from the published PDF specification (ISO 32000) and FIPS-197 (AES); no PDF library is included. The mock datasheets in `tests/data/` were made with ReportLab (BSD licence, a build tool only, not shipped with the app); `mock-dmq358-opamp.pdf` embeds a subset of the DejaVu Sans font (Bitstream Vera / DejaVu font licence, which allows embedding). The sizes of the TO-126, TO-220F and TO-251 footprints were read from KiCad's footprint library (CC-BY-SA 4.0 with a footprint exception); only the numbers were used.
- **G-code for GRBL-style controllers.** The Elegoo Phecda is assumed to behave like a GRBL machine (it is used with LaserGRBL and LightBurn). That is an assumption from public product information, not from a manual for the controller. See [DESIGN_NOTES.md](DESIGN_NOTES.md).

## Research

The ideas behind the router (A* maze routing, rip-up and reroute, PathFinder negotiated congestion, topological routing, planarisation) are described in the research notes with links: [docs/research/pcb-app-research-and-plan.md](docs/research/pcb-app-research-and-plan.md). No code from Freerouting, KiCad or any other router was used; the router here is written from scratch.

## Schematic symbols (0.12.0)

The schematic symbols in `src/solotrace/symbols.py` are drawn from scratch as lines, polygons and circles on SoloTrace's own grid; no symbol library or file from another program was copied. The IEC-style (box resistor) and US-style (zig-zag resistor) shapes are the long-standing conventions of schematic drawing, not a copy of any one program's drawings.
