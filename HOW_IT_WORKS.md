# How SoloTrace works

**WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN.** This page explains in plain English what the program reads, what it writes, and what it never does. For the reasoning behind the choices see [DESIGN_NOTES.md](DESIGN_NOTES.md).

## What it reads and writes

| It reads | When |
| --- | --- |
| `.solotrace` board files | File > Open, or a path given on the command line |
| Netlist text files | File > Import netlist text |
| KiCad `.kicad_mod` footprints | Parts > Import KiCad .kicad_mod |
| Your own parts in `~/.solotrace/parts/*.json` | At start |
| `~/.solotrace/config.json` | At start (notice accepted, last laser settings, recent files, favourites, which parts list was open) |
| `~/.solotrace/autosave.solotrace` | Only when you pick *File > Recover autosave* |

| It writes | When |
| --- | --- |
| `.solotrace` board files | File > Save (a board is plain, readable JSON that also embeds its part shapes, copper islands and ground-fill settings, so it opens anywhere) |
| Gerber zip, PDF, SVG, BOM CSV, netlist text, G-code files | Only when you pick an Export menu item and choose a file name |
| `~/.solotrace/parts/*.json` | When you save a footprint in the wizard |
| `~/.solotrace/config.json` | When you accept the first-start notice, export laser code, or open/save a board (recent files list) |
| `~/.solotrace/autosave.solotrace` | Every 2 minutes while the board has unsaved changes; deleted when you quit normally |

It **never** connects to the internet, never talks to your laser or your printer (you open the G-code in your own laser software), never installs anything, and never changes files you did not ask it to save.

## The web UI (the default since 0.8.0)

When you run `python3 src/main.py` or a launcher, SoloTrace starts a small HTTP server from the Python standard library on `127.0.0.1` (a random free port, or `--port N`) and opens `http://127.0.0.1:<port>/` in your browser. It only answers requests whose `Host` header is the local address, so nothing else on your network can reach it. The page (`src/solotrace/web/static/`) is plain HTML, CSS and JavaScript with no libraries; it asks the server for the picture of the board as data (every piece of copper, the outlines, the rubber bands) and draws it on a canvas, and sends every click, key and menu choice back as a command. The server holds the board, the undo stack and the tool state in `session.py`, which is the desktop editor with the window taken out: the same board, tidy, ground-fill and plane code answers both. Differences from the window: the page shows a ghost while you drag and the move is applied when you let go; *Save* is a download (the browser's downloads folder) and *Open* reads a file you pick; a board opened from a path on the command line can also be saved back to it (*File > Save to the opened file*). The page pings the server every 10 s; 90 s without a ping (the tab was closed) and the server stops, as does *File > Quit*. The autosave file and `config.json` are the same ones the window uses.

## The board

- Units are **millimetres**, Y points **up**. The screen normally shows the **component side, looking through the board**. Copper is on the other side.
- Parts sit at grid points (1.27 mm by default). Pins of DIPs and headers are 2.54 mm apart, and the router grid is 0.635 mm (a quarter of 2.54) so everything lines up.
- A **net** is a list of pins that must be connected, plus any **rigid pairs** (two pins of the net that must be joined directly). The wire tool adds pins to nets, and a yellow rubber-band line shows what is not yet routed.
- A **trace** is a list of points with one width per segment. Every segment is a straight capsule (a line with round ends), and a pad is a circle, oval or square polygon. Copper is simply the union of those shapes.
- **Chamfers:** whenever two segments meet at a corner, the corner is replaced by two shorter bends of 45° each. The chamfer leg is at least 0.9 mm or 1.5 × the trace width, whichever is larger, so a 10 mm trace gets a 15 mm chamfer. The route checker complains about any turn over 46°, so a hand-made 90° corner cannot survive.
- **SMD parts** (Pro) have rectangular copper lands with no hole and sit on the copper side: they are stored with *flip* on, so in the component-side view they appear mirrored, and their outlines go to the bottom silkscreen. Their pad sizes come from the makers' land-pattern drawings (docs/research/smd-land-patterns.md).
- **Pads:** *through-hole* has a drilled hole and a ring. *Deadbug* has no hole; the pad is stretched outwards by about 2.2 mm so you can bend the lead flat and solder it on the copper side. *Both* keeps the hole and the extra copper. The part definitions are checked so that pads stay at least 0.25 mm apart in all three styles.

## Copper islands

An island is a round, oval or rectangular piece of copper with its corners cut at 45 degrees (rectangles only). It is saved in the board file with its centre, width, height, shape and corner cut, and nothing else: it has **no net of its own**. Whenever the copper is worked out, each island takes the net of whatever touches it (a pad, a trace, a jumper pad; islands that touch each other are taken together). If two real nets touch it, it takes one of them and the checker reports the other as a clash, which is the short it is. Sizes are kept between 1 and 400 mm whatever made the island (a file, the editor or a script). An island nothing touches is its own little net and is kept clear of everything else. Because islands are ordinary copper once their net is known, the router steers round them, connections through them count as made, and every export contains them.

## Ground fill

With *Board > Ground fill* on, the board is copper except where it must not be. The program never cuts polygons; it describes the copper as a paint order that each output follows:

1. a rectangle covering the board, inset by the edge clearance, in copper;
2. every piece of copper that is not ground, grown by its own growth plus the gap, in bare board;
3. the fattened copper of those nets, then all the ordinary copper, in copper.

The growth of each shape is the wanted growth, cut down so that it keeps the gap from ground copper and the edge, and keeps the gap from any other net's shape even if that one grows by as much (half the free space each). Islands you placed do not grow.

To find floating fill, the fill is sampled along lines 0.05 mm apart; neighbouring intervals that overlap are joined into pieces, and each ground pin is looked up in its piece. Pieces with no ground pin are cut away (one polygon per run of rows), and the same is done once more across the other direction for slivers thinner than a row. Ground copper (pads, traces and islands of the ground net) counts as fill, so a thin ground trace through a narrow gap joins the pieces either side. Ground pins that sit on different pieces are shown as yellow rubber bands between the pieces. The editor draws the fill at once and does the floating-fill check about 0.4 s after the last change; Check and every export always use the finished fill.

Outputs: the editor and the PDF/SVG prints draw in the paint order; Gerber writes the fill as a dark region, switches to clear polarity (`%LPC*%`) for step 2 and back (`%LPD*%`) for step 3; the laser engine adds the fill to the copper intervals of each scan line (fill interval minus the cut intervals), so negative mode burns only the gaps.

## Thermal reliefs

With the ground fill or the back-side plane on, each ground pad (part pads, jumper pads, via pads, and copper islands on the ground net if the setting says so) gets a ring of bare board cut round it and a few copper spokes drawn across the ring afterwards. The spoke width is the one typed in, or, if a current was typed, the width that carries that current divided by the spoke count by the IPC-2221 outer-layer formula (the same formula as the width slider's amps readout). Round pads get radial spokes; ovals and rectangles get spokes leaving their long sides at right angles and their ends along the long axis; an island over 4 mm gets spokes 10 % of its shorter side wide (0.6 to 1.5 mm, never thinner than the board's) and one per 5 mm of perimeter. Before a spoke is kept it is checked against the copper of every other net nearby; a spoke that would come within the clearance is left out, and if none are left the pad keeps its solid connection and no ring is cut. The spokes count as ground copper when the fill is split into pieces, so a relieved pad still joins the fill. A part marked *heavy* gets spokes twice as wide; *solid* gets no relief.

## Back-side ground plane

The component side of the board is one copper sheet used as ground; nothing else is ever on it. Like the fill, it is a paint order: the plane rectangle (the board inset by the edge clearance), then bare rings round every hole whose lead is not ground (hole radius plus the clearance setting), then, for ground leads and vias, a relief ring and its spokes (or nothing for *solid* parts). A **via** is saved as a point; on the trace side it is a round pad of the via-pad size on the ground net, in the drill file a hole of the via-drill size. Connectivity: every ground pin whose pad has a hole, and every via, is on the plane, so they are one group; the fill pieces and copper groups join that group through any such pin or via. The router treats the plane group like already-joined copper, so it only draws traces from hole-less ground pins to the nearest via, ground pad or ground copper. Stitching vias are placed on a grid where a via pad keeps the clearance from other nets, is not under a part body, touches ground copper or the fill (and is not inside a cut of it), and is not inside another hole's clearance ring; "via at every ground pin" puts one at the far end of each hole-less ground pad so the via pad overlaps it. The stitching guide is f = c / (20 · s · sqrt(4.4)) for a spacing s (lambda/20 in FR4).

Outputs: the Gerber copper layer of the trace side becomes *L2,Bot* and a *Copper,L1,Top* file holds the plane (dark region, clear rings, dark spokes); the back-plane PDF/SVG draw the same paint order seen from the component side, so they are not mirrored; the laser job for the back uses the plane as a fill (the rings and reliefs become the burn), forces mirror off and says so in its header. The countersink list is simply every hole whose lead is not ground.

## Tidying wide traces

A trace that is 1.2 mm or wider gets three fixes, in this order, each checked against the real copper and the clearance rule:

1. If an end lies inside a pad of its own net but not on its centre (the router works on a 0.635 mm grid, so it often stops a little off-centre), the end is moved to the pad centre.
2. From the pad centre the trace first runs straight up, down, left or right for about the pad radius plus the trace width, then joins the rest of the trace at 45°. All four directions and a few ways of rejoining are tried; the shortest that fits wins, and running over the part's own body is avoided.
3. Corners are cut again with chamfers that may not shorten those straight exits, then lengthened where there is room.

A reshaped trace is only kept if everything of its own net that it touched (pads it ran over, branches ending on it, jumper pads) still touches it, with every branch end at least as deep inside it as before; otherwise only the end is moved onto the pad centre, or nothing changes. It must also be no closer to copper of any other net than it already was (thin traces only get step 1). This runs after auto-routing and, if *Auto-tidy* is ticked, a moment after the width slider stops. If a straight exit cannot fit (for example a 3 mm trace between 2.54 mm pitch pads), the trace keeps its old shape and the clash is marked in red.

## T-joints

Where a branch ends on another trace of its net, the branch is stopped on that trace's centre line, or pulled back by half the difference in width when the branch is the wider one, so its round end does not stick out of the far side. The end always stays inside the other trace's copper. This runs after routing, after tidying and after a drag.

## Dragging, trimming, splitting

- **Drag:** branches that end on the trace you drag move with it: each slides along its own last section until it meets the moved trace again (or gets a short 45° link), so it stays joined. The section you hold moves sideways (only at right angles to itself, in grid steps). Each neighbouring section keeps its direction and is lengthened or shortened to meet the moved line, so a 45° section stays 45°. A section that starts on a pad cannot move its pad end; a 45° link is added there. The result is chamfered like any trace.
- **Trim:** the clicked section is removed; what is left either side becomes separate traces.
- **Split:** the trace is cut in two at the clicked point; no copper is removed.

Edited traces count as hand-drawn, so Auto-route leaves them alone.

## Auto-place

Two placers (*Board > Auto-place algorithm*). **Annealing** is the one below. Since 0.12.1 it anneals four times from different random scatterings (sharing the time limit), keeps the cheapest layout, then polishes it: each part is tried one and two grid steps away in all eight directions and turned, and a change is kept when the total cost drops, until nothing helps. The cost is ratsnest length (plus 0.25 mm for every mm a line is off level or upright, since a trace there has to bend), 10 per crossing, 6 per unit of overlap or leaving the board, and 0.6 per mm of width plus height of the box round all the parts. **Routability** (experimental) uses the same moves with two extra cost terms: a RUDY-style congestion estimate (each net's bounding-box half-perimeter times its trace pitch, spread over the box and summed on a 5 mm grid, against the room each cell has left once part bodies are taken out; the overflow is wire that will not fit) and a count of pads hemmed in by other parts on all four sides within 1.6 mm; its temperature comes from the spread of random moves and cools by the acceptance rate (VPR's schedule), with the move range shrunk to keep about 44 % of moves accepted, and it cools faster when the time limit would otherwise cut it off hot. In measurements it did not beat Annealing (DESIGN_NOTES.md).

Simulated annealing (random moves that are accepted if they help, or sometimes if they don't, less often as time goes on). It moves, rotates and swaps parts that are not locked. The score is the total length of the shortest ratsnest (minimum spanning tree per net) plus a penalty for each crossing of two airwires plus a large penalty for overlaps and parts off the board. It runs on a copy of the board in the background and you can cancel it.

## Auto-route

Three drivers share the same grid, search and checks (*Board > Auto-route algorithm*):

- **Classic** is the sequence below, tried with up to six net orders.
- **Negotiated congestion** (PathFinder, McMurchie & Ebeling 1995, as in VPR): pass 1 routes every net with the search allowed to run through other nets' copper at no extra cost, so each takes its best path. After every pass the cells where two or more nets' copper (plus clearance) overlap are found; every such cell gets a history cost (+1 per pass), and the present-congestion price starts at 0.5 on pass 2 and is multiplied by 1.3 each pass (capped at 1000). On later passes only the nets in conflict are torn up and re-searched, paying price × (number of other nets in the cell) + history per cell. Once the price reaches 1, a jumper may be taken at five times its usual cost, so it is used only where contested copper costs more. The loop stops when no cell is shared (usually 3 to 15 passes), after 30 passes, or after 8 passes without improvement; converged nets are then checked against exact geometry, and anything still in conflict is handed to the classic sequence below (rip-up, jumpers) with the history costs cleared. Nets are visited in ascending bounding-box size, then widest first, which the net-ordering literature favours; the result does not depend much on that order.
- **Auto** runs negotiated once, and only if a connection is left or a jumper was needed runs the classic tries within the time budget; the best result (fewest unrouted, then fewest jumpers, then shortest) is kept.

The classic sequence:

1. Nets are ordered: wide nets first, then short nets first.
2. **Rigid pairs first.** Pairs marked rigid (Shift + Wire) are routed before anything else in their net, each as one pin-to-pin search, and those traces are flagged so the editor can mark them with a thin orange centre line.
3. Each remaining connection is searched with **A\*** on a 0.635 mm grid. The search state is *position and heading*, and a turn costs extra. Moves are straight or diagonal, and a 90° turn costs as much as two 45° turns, so it prefers long straight runs and gentle bends instead of staircases.
4. Each width class has its own obstacle map, so a 5 mm trace keeps further away from other copper than a 0.8 mm one. A step under a part's body (away from its pins) costs a little extra, and a lot extra with *Keep traces out from under parts*.
5. A found path is **checked with exact geometry** (the real copper shapes, with the real clearance). If it fails, the offending grid cell is forbidden and the net is searched again.
6. If a net cannot be routed, a "soft" search is allowed to pass through other nets. Those nets are torn out (**rip-up**) and routed again after the blocked one. This is limited: at most 3 tear-outs per net, 40 in total per round, 3 rounds.
7. If a net still fails, a **jumper pass** looks for an orthogonal wire link of 5.08 to 15.24 mm (2.54 mm steps) that lands on free pads and doesn't pass over a part's body or another jumper.
8. Finally, corners on wide traces are enlarged to the chamfer rule, and every trace is tidied as described above.

Traces you drew yourself are kept. This is **not** a full PathFinder router: it has no per-cell "history cost" that grows over repeated rounds. The research notes explain the idea and why it was left for later.

## The in-browser version (nothing to install)

`docs/app/` on GitHub Pages is the same web page with the server taken away. `tools/build_web_app.py` copies the page from `src/solotrace/web/static/` and packs the editor's Python (everything in `src/solotrace` except the tkinter window) into `solotrace-py.zip`. When you open the page, `worker.js` starts a Web Worker, which downloads Pyodide 0.29.5 (CPython compiled to WebAssembly) from `cdn.jsdelivr.net`, unpacks the zip into Pyodide's in-memory file system and calls `solotrace/web/api.py`, the same function the local server calls for every request. The page sends its requests to the worker instead of over HTTP and gets the same answers. In the browser there are no threads, so long jobs (auto-route, auto-place) run straight through and send progress messages as they go; the page cannot cancel them. The folder where the desktop and server versions keep `config.json`, the autosave and your own parts is mounted on the browser's IndexedDB, so they survive a reload. Nothing about your board leaves the page: there is no server to send it to. The only downloads are Pyodide (once, then cached by the browser) and the page's own files from GitHub Pages.

## Moving a part over laid traces

Traces follow a part (since 0.12.1, `follow_part` in `tidy.py`, called by `Board.move_part`, `rotate_part`, `flip_part` and `mirror_part`): before the move the part's pad positions are noted; after it, every trace or jumper end that sat on one of those pads is moved to the pad's new place, a corner is added where the section next to it would slant (45 degree jog, or a square corner when the offset is under 0.6 mm), and branches that T-joined a moved trace slide along to meet it again. The usual trace tidy then runs on those traces, and its result is thrown away if it would leave an odd angle. The move itself is not checked against other copper, so it can still put a pad on another net's trace, which is a short. While you drag, the editor tries the part at the mouse position (`probe_part` in the web UI, the move itself in the window) and draws a red ring on every pad or trace closer than the clearance; when you let go, the status bar says how many collisions there are and what to do (`after_part_edit` in `drc.py`). Check finds the same things, plus one more: a part mounted under the board (mirrored) and soldered flat is pressed against the copper, so its body over a trace of another net is a warning; on header pins it is only a note.

## The wire lock

With the Wire tool the editor works out, at every mouse move, which pin a click would connect to (`Board.pin_lock`): the pad whose copper edge is nearest the cursor, within about 14 screen pixels (clamped to 1.4 to 3 mm on the board). It draws a solid green circle there and snaps the rubber band to it. If that pin is the one you started from, the mark is a grey dashed ring and a click does nothing. The web UI gets the answer from the server (the `hover` reply carries a `lock`), because the board lives in Python.

## Hole strips

A hole strip is a single oval pad that lists several holes (`holes` in the part file). To the rest of the program it is one pin: one net, one place to wire to. Every hole is drilled (the Gerber and laser exports use `Board.drills()`), and the whole bar is flat copper you can solder to. The breakout boards use a strip on each module pin, overlapping the module's pad so the two are one piece of copper.

## Antennas, keep-outs and coils

An antenna or coil part carries its own copper (`strokes` in the part file: a polyline and a width) and one or more keep-out boxes (`keepouts`). The copper is ordinary copper: it is in the Gerber, the laser job and the checks, and a stroke named after a pin is on that pin's net. The keep-out is a box where no other copper may be: Check reports any (kind `keepout`), the ground fill and the back-side plane skip it, and the autorouter will not run through it. Some parts also list `ties`: pins joined by a wire you solder by hand (the coil's inner end and its landing pad); those pins count as one connection and nothing is routed between them.

The antenna lengths come from the quarter-wave formula and the coil inductance from a sum of straight-bar inductances; both are estimates, explained in [docs/research/pcb-antennas.md](docs/research/pcb-antennas.md).

## 3D-printed resist (very experimental)

The same copper shapes the laser export burns around are instead filled with straight plastic lines for a filament printer to lay over the copper-clad board, one layer thick. The one number that matters is the nozzle height: the board sits on the bed, so the nozzle must stop *board thickness + layer height + Z offset* above it. SoloTrace refuses a height under 0.05 mm above the board and refuses to make anything until you tick that you have read the warning, but it cannot know your printer: a wrong board thickness, a bed levelled on something else, or a printer that homes Z against the board will crash the nozzle into it. It writes only a G-code file and never talks to a printer. Nothing about it has been run on real hardware.

## The schematic tab

The sketch is a drawing that edits the board's connection list; it never keeps a second list of its own. The `.solotrace` file has an optional `schematic` section: where each symbol sits, the wires (polylines on whole-number points, 1 unit = 2.54 mm), the net labels and the no-connect marks. Parts, values and nets are stored where they always were.

- **What touches what:** two things touch when they are on the same point, or when the end of a wire (or a pin, or a label) lies on the inside of another wire. Wires that merely cross do not join. Labels with the same name are one net. This is worked out with union-find (`schematic.groups`), the same trick the board uses for copper.
- **An edit changes the board by the difference:** before and after every edit the groups of pins are worked out; pins that were together and are not any more are taken apart (the bigger part keeps the net and its traces), pins that are together now are joined, and a label renames the net. Anything the edit did not touch is left alone, so connections made only in the layout are not lost. Traces are never deleted by a schematic edit.
- **Moving or turning a symbol** takes the wire ends and labels on its pins with it, and keeps those wires square by adding a corner.
- **Layout to schematic:** a part added in the layout gets a symbol in a free spot when the Schematic tab is opened; a deleted part loses its symbol; a connection made only in the layout is shown as a dashed line (and *Draw them as net labels* puts labels on its pins). Wires that no longer match the board are counted; *Make the board match the drawing* joins them, it never splits anything.
- **Place and route from sketch** is Auto-place (parts parked outside the board count as badly placed, so they are scattered first) followed by Auto-route in the same background-job machinery, with the same progress bar and Cancel.
- **Symbols** are lines, polygons, circles and text on whole-number pins (`symbols.py`); a symbol turned in 90 degree steps or mirrored keeps its pins on the grid, so a wire end and a pin can only meet exactly or not at all.

## Part from a datasheet PDF

Nothing leaves your computer: the PDF is read by SoloTrace's own Python code (`pdftext.py`, no add-ons), in the local app or inside the browser page. It finds every object in the file, decodes the compressed streams, walks the pages and runs each page's drawing instructions far enough to know where every letter is and how big it is (pictures are skipped, so a scanned datasheet has no text). Files that open without a password but are "secured" against copying are decrypted with the empty password, as a PDF viewer does; a file that needs a password is refused.

`datasheet.py` then looks for package names (PDIP-8, SOIC-16, TO-220, TO-126...) and for pin names in three kinds of places: pin tables (a line with a pin number and a name), package sketches (a pin number with a name next to it, or just above or below it) and short lists (*1. Base 2. Collector 3. Emitter*). Each place is scored by how well it fills pins 1 to N for the package's pin count; the best one is used and missing pins are filled from the others. The result is only shown to you: nothing is saved until you press *Save part and place*, and the saved part is a copy of a library footprint with your labels (`labels` in the part file). Details and limits: [docs/research/datasheet-import.md](docs/research/datasheet-import.md).

## DRC

The checker measures the real copper shapes: clearance between different nets, edge clearance, width, corner angle, ring size, jumper length and crossings, and unrouted pins.

## Exports

- **Gerber:** RS-274X, coordinates in millimetres with 4.6 format. Traces are drawn with round apertures (so the capsule ends are right), pads and polygons as regions. The copper layer is labelled *bottom copper* and uses the same coordinates as the design view, which is how a fab expects a single-sided board whose copper is on the back. Files: copper, board outline, silkscreen (component outlines), and an Excellon drill file. There is no soldermask layer.
- **1:1 PDF/SVG:** the page is exactly the board size. For toner transfer use the mirrored version.
- **BOM:** parts grouped by name and value.

## Laser G-code

The exporter works out, for each scan line, the exact stretches that must be burned, instead of converting an image. That gives sharp edges and lets the **trace adjust** and **gap** settings be exact:

- *Negative:* burn the whole board area **except** copper, shrunk or grown by *trace adjust*, and keep a border. Paint is left only where copper is wanted.
- *Isolation:* burn only a band *gap* mm wide around the copper (copper grown by *trace adjust* first).
- *Positive:* burn the copper itself.

Negative adjust is done by "eroding" the copper shapes through their edges, which is exact for the capsule and polygon shapes used here. Scan lines run along X, every *line interval* mm, optionally alternating direction and optionally repeated at 90° (cross-hatch) or several passes. G-code uses `G21 G90`, a rapid `G0` to the start of each run and `G1 X.. S.. F..` along it. With **M4** (GRBL "dynamic power") the controller scales power with speed; with **M3** the exporter adds a zero-power run-in and run-out (*overscan*). Drill centres get a short dot. The time estimate is distance divided by speed plus rapids, and is not a promise.

**What is assumed, not known:** that the Phecda behaves like a GRBL machine (the manual names LaserGRBL and LightBurn), that `$30` matches the S max you enter, and that laser mode (`$32=1`) is on. No file has been run on a real Phecda. See [docs/research/phecda-laser-notes.md](docs/research/phecda-laser-notes.md).
