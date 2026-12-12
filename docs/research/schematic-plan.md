# Plan: a Schematic tab, and "Place and route from sketch"

Status: **milestone 1 is built in 0.12.0-wip** (17 Nov 2026); milestones 2 and 3 are still plans. The text below is the
plan as written before building; "What milestone 1 does, and where it differs from the plan" at the end says what
exists.

## What Matthew asked for

A sketch (schematic) tab next to the layout tab, switching back and forth, and an autoroute from the sketch: draw what
connects to what with proper symbols, then let SoloTrace place the parts and route the board.

## Why it is less work than it sounds

The layout side already has everything a schematic needs to feed:

| Already there | Where | What the schematic tab uses it for |
| --- | --- | --- |
| Parts with references and values (`Placed`: ref, part_id, value, pin_labels) | `board.py` | Every symbol *is* a board part: same ref (R1, U2), same value |
| Nets: named lists of pins `REF.pad`, with classes (Signal, Power...) | `board.py` (`Net`, `connect`, `disconnect`, `rename_net`) | A schematic wire is a `connect`; a net label is a net name |
| Pin labels and pinout presets (E C B, G D S, IN GND OUT...), and the datasheet importer | `library.py`, `datasheet.py` | Which pad is the transistor's base, so the right pin of the symbol goes to the right pad; labelled boxes for chips |
| Auto-place (`auto_place`, scatters parts that start off the board) | `placer.py` | Placing parts that exist only in the schematic so far |
| Autorouter with jumpers, run as a background job with progress and cancel | `router.py`, `web/session.py` | The "route" half of *Place and route from sketch* |
| Undo stack of board snapshots, the board file format | `web/session.py`, `board.py` | The schematic is saved in the same file, so undo and save cover it for free |

So the new work is: symbols, a schematic editor, and keeping the two views in step.

## Decisions taken (say if any should change)

1. **Web UI only** for the schematic. The desktop (tkinter) window keeps showing the layout and **keeps the schematic
   data** when it saves (it uses the same `Board` class). An old SoloTrace (0.11 or earlier) opens a file with a
   schematic but drops the schematic if it saves it; the file format version goes up and the README says so.
2. **One list of connections, two views.** The board's nets stay the single truth. The schematic is a drawing that
   *edits* those nets: drawing a wire between two pins connects them, deleting the last wire between them disconnects
   them, a net label names the net. There is no "Update layout" step to forget; a change in either tab is in the
   other at once. (The alternative, a separate schematic netlist pushed to the board on a button, was rejected: two
   lists can disagree, and that is where other programs lose people's work.)
3. **Symbols:** proper symbols for the common parts, **IEC style by default** (rectangle resistor, as UK and European
   schools draw it), with an option for US style (zig-zag). Everything else is a box with its pin names.
4. **Netlist import from KiCad** comes after the schematic tab (milestone 3), as the cheap way to bring in a
   schematic drawn elsewhere. Its file format and footprint names are to be checked against KiCad's own
   documentation at build time, not written from memory.

## How it works

### Data (in the `.solotrace` file, new optional `schematic` section)

```
schematic:
  symbols: { "R1": {x, y, rot, mirror}, "U1": {...}, ... }     # one per board part; position on a 2.54 mm grid
  wires:   [ [[x, y], [x, y], ...], ... ]                      # polylines; ends on pins, wires or junctions
  labels:  [ {x, y, net: "5V", kind: "net" | "power" | "ground"} ]
  noconnect: [ "U1.5", ... ]                                   # pins deliberately left open (no warning)
  style: "iec" | "ansi"
```

The schematic stores only the drawing. Parts, values and nets stay where they are now.

### Keeping the two views in step (`schematic.py`, new, no UI code, fully unit-tested)

- **Schematic connectivity:** wire ends that touch a pin, a wire end or a junction dot are joined (union-find, as
  `Board.components` already does for copper). Labels with the same name join their groups; a ground flag is the
  net `GND`.
- **Schematic edit to board:** after each edit the new groups are compared with the board's nets and only the
  difference is applied (`connect`, `disconnect`, `rename_net`). A net that is split keeps its traces on the bigger
  half; traces left joining the two halves are shown as shorts in red by the existing check, never deleted.
- **Board edit to schematic:**
  - a part placed on the board gets a symbol in a free spot at the edge of the sheet;
  - a part deleted on either side is deleted on both (after the usual confirm);
  - a connection made with the layout Wire tool appears in the schematic as a dashed "not drawn yet" line, with a
    one-click *Draw it* that adds a wire (or a label, when the pins are far apart).
- **Parts that exist only in the schematic** are parked in a row beside the board, as auto-place already expects.

### Symbols (`symbols.py`, new)

Drawn from lines, arcs and circles, so they scale cleanly and export to SVG and PDF:

- **Two-pin parts:** resistor, capacitor (plain and polarised), inductor, diode, LED, Zener, fuse, crystal,
  battery, speaker / buzzer.
- **Transistors:** NPN, PNP, N- and P-MOSFET. Which pad is B / C / E or G / D / S comes from the part's pin labels
  (TO-92, TO-220 and TO-126 presets). If a transistor has none, the pinout chooser opens when it is placed.
- **Others:** pot, switches (push, slide, toggle), relay coil and contacts, voltage regulator (IN, GND, OUT box).
- **Power flags:** ground, 5V, 3V3, VCC, VIN and any name typed. These are labels, not parts, so they get no
  footprint.
- **Everything else** (chips, modules, connectors, datasheet parts) is a box. The pins are named from the pin
  labels, in physical order at first (left side pins 1..n/2, right side the rest, like the chip itself); a later
  step lets the user drag pins to another side.

### The Schematic tab (web UI)

- **Tabs** at the top: **Schematic | Layout**. Each tab keeps its own zoom and scroll. The parts list on the left is
  shared: clicking a part in the Schematic tab places its symbol.
- **Tools:**
  - Select / move, rotate (R), mirror (M), delete;
  - **Wire**, using the same green lock circle on the pin a click would join;
  - **Label** and **Power** (GND, 5V, 3V3...);
  - **No-connect** (X) on a pin left open on purpose;
  - **Value** (double-click a symbol: 10k, 100n, 1N4148).
- **Cross-probing:** selecting a part or net in one tab selects it in the other, so you can see where R3 ended up.
- **Check (schematic):**
  - a pin with nothing on it (unless marked no-connect);
  - a net with only one pin;
  - two power flags on one net (5V tied to GND);
  - a transistor without a pinout;
  - a symbol whose part has no footprint pins left.
- **Place and route from sketch:** auto-place the parts that are not on the board yet (or all of them, if asked),
  then run the autorouter with jumpers. It reuses the background job, progress and cancel, so a 7th-gen i3 shows it
  is alive.
- **Export:** the schematic as SVG and PNG, and as a page in the PDF export. This is also how screenshots of it get
  into the README and the guide.

## Milestones

| | Contents | Size |
| --- | --- | --- |
| **M1, 0.12.0-wip** | Data section, `schematic.py` connectivity and schematic-to-board sync, `symbols.py` (common symbols plus the box), the Schematic tab with place, move, rotate, wire, label, power, delete, undo, *Place and route from sketch*, a demo (555 LED flasher drawn as a schematic, then placed and routed), tests, docs, screenshots | One long session |
| **M2, 0.12.x** | Board-to-schematic sync (new parts, layout-only connections dashed with *Draw it*), deletes on both sides, cross-probing, schematic Check, net split / merge with traces kept, SVG / PNG / PDF export, US style symbols | One session |
| **M3, 0.13.0** | KiCad netlist import with a footprint-name mapping table (unknown footprints ask), moving pins on box symbols, schematic in the desktop window (view only), polish from Matthew's first real use | One session |

## Tests planned

- **Connectivity:** wires, junctions, labels and power flags give the expected nets; touching rules, such as a wire
  crossing another wire *without* a dot not joining.
- **Sync:** every edit in either tab leaves board nets and schematic groups equal (checked after each step of
  scripted edit sequences, plus random edit sequences).
- **Traces are never deleted** by a schematic edit; shorts appear in Check instead.
- **Round trip:** save and load keep the schematic; the desktop window keeps it; a 0.11 file opens with an empty
  schematic and symbols made for its parts.
- **Browser:** Playwright draws the 555 flasher in the Schematic tab, runs *Place and route from sketch* and checks
  that the board ends up fully routed and DRC-clean; the same in the Pyodide version.
- **Speed:** schematic edits on a 60-part board stay under 50 ms in the browser on the development machine (checked,
  so a slow PC stays usable).

## Risks and honest unknowns

- The sync rules are the hard part. Edge cases (a wire dragged across a pin, a label renamed onto an existing net,
  undo in the other tab) need the random edit tests above before anyone relies on it.
- Auto-place plus autoroute on a board of more than about 30 parts can still leave connections unrouted; the result
  will say how many and offer jumpers, as now.
- Box symbols in physical pin order are correct but not pretty for big chips; moving pins comes in M3.
- Nobody has drawn a real circuit in it yet: Matthew's first use will decide the polish list.

## Not planned

Hierarchical sheets, buses, simulation (SPICE), multi-sheet designs, a symbol editor beyond moving pins, and
importing EasyEDA or Eagle schematics (KiCad netlists only, in M3).

## What milestone 1 does, and where it differs from the plan (0.12.0-wip)

Built: the `schematic` data section (file version 2), `src/solotrace/schematic.py` (union-find connectivity, the
"apply the difference" sync, moves that take wires along, board-only connections shown dashed and drawn as net
labels, `mismatch` and `sync_to_board`), `src/solotrace/symbols.py`, `src/solotrace/web/schsession.py`,
`src/solotrace/web/static/schematic.js`, Place and route from sketch, the 555 demo drawn as a sketch, 24 tests.

Differences from the plan:

- Layout-side changes are **not** copied into the drawing (that was milestone 2): they show as dashed lines, with
  a one-click *Draw them as net labels*, and drawn connections the board lacks are counted with a button to join
  them.
- No cross-probing between the tabs, no schematic Check, no export of the sketch: milestone 2.
- "Draw it" draws net labels on the pins instead of routing a wire (a wire needs a route across the sheet; labels
  always work and are how the demo draws its power rails too).
- The pinout chooser does not open when a transistor is placed: it stays a box with pin numbers until the
  *Pin labels* in the panel are set (B C E or G D S), then the symbol changes and its wires follow the pins.
- Zener and polarised-capacitor variants are on the symbol toggle; the US style changes the resistor and the pot
  (other symbols are the same in both styles for now).
- Net labels with different names on one wire silently take the first name.
- One bug found by the random-edit test and fixed: a label dragged along with a pin renamed an unrelated net and
  re-joined a net that had just been split.
- Not measured on a 7th-gen Core i3. Not tried in Firefox or Safari.

## What changed after the first try (0.12.1-wip)

The first feedback was that sketching first is slower than it is worth for a quick and dirty board. So the Schematic tab is **off by default**; *Board > Show the Schematic tab* turns it on and the choice is kept in the settings file. The sketch code, the file section and the Place and route button are unchanged; they are simply not shown until asked for. This is a reminder that the plan's premise (people want to draw first) is unproven: if few people switch the tab on, milestones 2 and 3 should wait. Two things from the same feedback landed in the layout side: traces follow a moved part, and a transistor without a pinout is drawn as a transistor (pad numbers on its legs) instead of a box.
