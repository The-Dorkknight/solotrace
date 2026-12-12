# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
# WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
"""Make a part from a datasheet PDF: guess the package and read the pin names.

Two things are read from the words of the PDF (see :mod:`pdftext`):

* the **package**: names like PDIP-8, DIP14, SOIC-16, TO-220, TO-126, TO-92, SOT-23-5... each is
  matched to a footprint in the library (or a DIP / single-row one of the right size is made);
* the **pin names**, from three kinds of evidence: pin tables (a row with a pin number and a name, in
  either order), pin drawings (a pin number with a name beside it, above or below it, as in the
  package sketch), and short lists such as ``1. Base 2. Collector 3. Emitter``.

Every candidate is scored by how well its pin numbers fill 1..N for the package's pin count; the best
one is used and gaps are filled from the others. It is a best guess from the text only: pictures
(a scanned datasheet) cannot be read, and a datasheet with several packages may number them
differently. The result is always shown for checking before it is saved.
"""
from __future__ import annotations

import copy
import re
from collections import Counter, defaultdict
from typing import Callable, Dict, List, Optional, Tuple

from . import library
from .parts import PartDef
from .pdftext import PdfError, Word, read_words

__all__ = ["analyse", "make_part", "DatasheetResult", "PdfError", "footprint_for", "clean_label"]

# --------------------------------------------------------------------------- packages
# (regex, kind, pin count or None = from the regex group). Matched on page text with words joined by spaces.
_PKG = [
    (r"\b(?:PDIP|SPDIP|CDIP|DIP|DIL|PDIL|MDIP)[\s\-]?(\d{1,2})\b", "DIP", None),
    (r"\b(\d{1,2})[\s\-]?(?:pin|lead|ld)s?[\s\-]+(?:plastic[\s\-]+)?(?:P?DIP|DIL|dual[\s\-]in[\s\-]line)", "DIP", None),
    (r"\b(?:SOIC|SOP|SO|SOIC[\s\-]?N|SOIC[\s\-]?W)[\s\-]?(\d{1,2})\b", "SOIC", None),
    (r"\b(\d{1,2})[\s\-]?(?:pin|lead|ld)s?[\s\-]+SOIC", "SOIC", None),
    (r"\b(?:SIP|SIL|SSIP)[\s\-]?(\d{1,2})\b", "SIP", None),
    (r"\bTO[\s\-]?220\s?(?:F|FP|FN|FULLPAK|ISO|AB[\s\-]?F)\b|\bFULL\s?PAK\b|\bISOWATT\s?220\b", "TO220F", 3),
    (r"\bTO[\s\-]?220(?:AB|AC)?(?:[\s\-]?3)?\b(?![\s\-]?(?:F|FP|FULLPAK|[2-9]\d?\b|-?11|-?15))", "TO220", 3),
    (r"\bTO[\s\-]?220(?:AC)?[\s\-]?2\b|\bTO[\s\-]?220AC\b", "TO220_2", 2),
    (r"\bTO[\s\-]?126\b|\bSOT[\s\-]?32\b|\bTO[\s\-]?225\b", "TO126", 3),
    (r"\bTO[\s\-]?251\b|\bI[\s\-]?PAK\b", "TO251", 3),
    (r"\bTO[\s\-]?92\b", "TO92", 3),
    (r"\bTO[\s\-]?247\b|\bTO[\s\-]?3P\b", "TO247", 3),
    (r"\bTO[\s\-]?252\b|\bD[\s\-]?PAK\b", "TO252", 3),
    (r"\bTO[\s\-]?263\b|\bD2[\s\-]?PAK\b|\bD²PAK\b", "TO263", 3),
    (r"\bSOT[\s\-]?223\b", "SOT223", 4),
    (r"\bSOT[\s\-]?23[\s\-]?5\b|\bSC[\s\-]?74A\b|\bTSOT[\s\-]?23[\s\-]?5\b", "SOT23_5", 5),
    (r"\bSOT[\s\-]?23[\s\-]?6\b|\bTSOT[\s\-]?23[\s\-]?6\b", "SOT23_6", 6),
    (r"\bSOT[\s\-]?23(?:[\s\-]?3)?\b(?![\s\-]?[56])", "SOT23", 3),
]
_FIXED = {"TO220F": "TO220F_3", "TO220": "TO220_3", "TO220_2": "TO220_2", "TO126": "TO126_3", "TO251": "TO251_3",
          "TO92": "TO92", "TO247": "TO247", "TO252": "SMD_TO252", "TO263": "SMD_TO263", "SOT223": "SMD_SOT223",
          "SOT23_5": "SMD_SOT23_5", "SOT23_6": "SMD_SOT23_6", "SOT23": "SMD_SOT23"}
_SOIC = {8: "SMD_SOIC8", 14: "SMD_SOIC14", 16: "SMD_SOIC16", 18: "SMD_SOIC18W", 20: "SMD_SOIC20W",
         24: "SMD_SOIC24W", 28: "SMD_SOIC28W"}
_DIP_OK = set(range(4, 65, 2))


def footprint_for(key: str) -> Optional[PartDef]:
    """The footprint for a package key: a library id, or ``DIPn_N`` / ``DIPn_W`` / ``SIPn`` made on the spot."""
    if key in library.BUILTIN:
        return library.BUILTIN[key]
    m = re.fullmatch(r"DIP(\d+)_([NW])", key)
    if m and int(m.group(1)) in _DIP_OK:
        return library.dip(int(m.group(1)), 7.62 if m.group(2) == "N" else 15.24)
    m = re.fullmatch(r"SIP(\d+)", key)
    if m and 2 <= int(m.group(1)) <= 40:
        p = library.header(int(m.group(1)), 1)
        p.id, p.name = key, "SIP-%s single row, 2.54 mm" % m.group(1)
        return p
    return None


def _pkg_key(kind: str, n: int, text: str) -> Optional[str]:
    if kind == "DIP":
        if n not in _DIP_OK:
            return None
        wide = n >= 32 or (n >= 24 and re.search(r"\b(?:600\s?mil|0\.6\s?(?:in|\")|15\.24)", text) is not None)
        return "DIP%d_%s" % (n, "W" if wide else "N")
    if kind == "SOIC":
        return _SOIC.get(n)
    if kind == "SIP":
        return "SIP%d" % n if 2 <= n <= 40 else None
    return _FIXED.get(kind)


def find_packages(pages_text: Dict[int, str]) -> List[dict]:
    """[{key, label, n, count, pages}] most mentioned first (through-hole before SMD on a tie)."""
    found: Dict[str, dict] = {}
    alltext = " ".join(pages_text.values())
    for pno, txt in pages_text.items():
        for rx, kind, n0 in _PKG:
            for m in re.finditer(rx, txt, re.I):
                try:
                    n = n0 if n0 is not None else int(m.group(1))
                except (IndexError, TypeError, ValueError):
                    continue
                key = _pkg_key(kind, n, alltext)
                fp = footprint_for(key) if key else None
                if fp is None or len(fp.pads) < 2:
                    continue
                e = found.setdefault(key, {"key": key, "n": len(fp.pads), "count": 0, "pages": [], "name": fp.name,
                                           "smd": fp.kind == "smd", "said": m.group(0).strip()})
                e["count"] += 1
                if pno not in e["pages"]:
                    e["pages"].append(pno)
    out = sorted(found.values(), key=lambda e: (-e["count"], e["smd"], e["key"]))
    for e in out:
        e["label"] = "%s - \"%s\" found %d time%s (page %s)" % (e["name"], e["said"], e["count"], "" if e["count"] == 1 else "s",
                                                             ", ".join(str(p) for p in e["pages"][:4]))
    return out


# --------------------------------------------------------------------------- pin names
_SYN = {"base": "B", "collector": "C", "emitter": "E", "gate": "G", "drain": "D", "source": "S", "anode": "A",
        "cathode": "K", "ground": "GND", "gnd": "GND", "input": "IN", "output": "OUT", "adjust": "ADJ",
        "adj": "ADJ", "common": "COM", "trigger": "TRIG", "threshold": "THR", "discharge": "DIS",
        "control": "CTRL", "reset": "RESET", "vcc": "VCC", "vdd": "VDD", "vss": "VSS", "vee": "VEE",
        "supply": "V+", "enable": "EN", "shutdown": "SHDN", "feedback": "FB", "inverting": "IN-",
        "non-inverting": "IN+", "noninverting": "IN+", "sense": "SENSE", "bypass": "BYP", "mt1": "MT1",
        "mt2": "MT2", "tab": "TAB"}
_STOP = {"pin", "pins", "no", "no.", "nr", "name", "names", "type", "i/o", "function", "functions", "description",
         "package", "packages", "table", "figure", "fig", "top", "view", "note", "notes", "the", "a", "an", "and", "or",
         "of", "to", "for", "in", "on", "is", "are", "see", "page", "rev", "revision", "v", "w", "hz", "mw", "ma", "ua",
         "ns", "us", "ms", "pf", "nf", "uf", "%", "°c", "c/w", "max", "min", "typ", "unit", "units", "symbol",
         "parameter", "conditions", "test", "value", "values", "rating", "ratings", "absolute", "maximum", "case",
         "style", "mm", "inch", "inches", "mil", "dim", "nc/dnc", "not", "connected", "pdip", "soic", "dip", "sop",
         "to-220", "to-92", "to-126", "sot-23", "plastic", "lead", "leads", "front", "back", "bottom", "side",
         "number", "order", "ordering", "information", "device", "part", "marking", "features", "applications",
         "electrical", "characteristics", "typical", "copyright", "www", "data", "sheet", "datasheet", "product",
         "products", "preliminary", "rohs", "pb-free", "lead-free", "halogen"}
_NAME_RX = re.compile(r"^[A-Za-z0-9_+\-/#~.\[\]()']{1,12}$")
_NUM_RX = re.compile(r"^(?:pin)?(\d{1,2})[.:)]?$", re.I)


def clean_label(t: str) -> str:
    """A pin name as a short board label: synonyms (Base -> B, Ground -> GND), no spaces, at most 6 characters."""
    t = t.replace("−", "-").replace("–", "-").replace("—", "-").replace("¯", "").strip(",;:")
    t = t.replace("̅", "").replace("‾", "")
    if t.lower() in _SYN:
        return _SYN[t.lower()]
    t = re.sub(r"\s+", "", t)
    return t[:6]


def _norm(t: str) -> str:
    return (t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\u00af", "")
            .replace("\u0305", "").replace("\u203e", "").replace("\u2019", "'").strip(",;:"))


def _name_ok(t: str) -> bool:
    t = _norm(t)
    if t in ("-", "--"):
        return False
    if not t or not _NAME_RX.match(t) or not re.search(r"[A-Za-z]", t):
        return False
    lo = t.lower()
    if lo in _SYN:
        return t != lo                                          # "Ground" or "GND", not "ground" in a sentence
    if lo in _STOP or re.fullmatch(r"\d+(?:\.\d+)?(?:[a-z]{1,3}|[munpkMG]?(?:A|V|W|F|H|Hz|s|Ohm))", t):
        return False
    up = sum(1 for c in t if c.isupper() or c.isdigit() or c in "+-/#_~")
    if up >= max(1, len(t) - 2) or (len(t) <= 4 and t[0].isupper()):
        return True
    return bool(re.fullmatch(r"n[A-Z][A-Z0-9]*", t))          # nRESET, nCS


def _num(t: str) -> Optional[int]:
    m = _NUM_RX.match(t.strip())
    if not m:
        return None
    v = int(m.group(1))
    return v if 1 <= v <= 64 else None


def _lines(words: List[Word]) -> List[List[Word]]:
    """Words of one page grouped into lines (upright text), left to right."""
    ws = sorted((w for w in words if w.upright), key=lambda w: (-w.y, w.x))
    lines: List[List[Word]] = []
    for w in ws:
        if lines:
            ln = lines[-1]
            ref = ln[0]
            if abs(w.y - ref.y) <= 0.45 * max(ref.size, w.size, 1.0):
                ln.append(w)
                continue
        lines.append([w])
    for ln in lines:
        ln.sort(key=lambda w: w.x)
    return lines


class Candidate:
    def __init__(self, kind: str, page: int, pins: Dict[int, str]) -> None:
        self.kind, self.page, self.pins = kind, page, pins

    def coverage(self, n: int) -> Tuple[int, int]:
        inside = sum(1 for k in self.pins if 1 <= k <= n)
        return inside, len(self.pins) - inside

    def __repr__(self) -> str:
        return "Candidate(%s p%d %s)" % (self.kind, self.page, self.pins)


def _from_lines(lines: List[List[Word]], page: int) -> List[Candidate]:
    """Pin tables and inline lists. A table is a run of rows on one page; several runs give several candidates."""
    out: List[Candidate] = []
    cur: Dict[int, str] = {}
    gap = 0

    def close() -> None:
        nonlocal cur
        if len(cur) >= 2:
            out.append(Candidate("table", page, dict(cur)))
        cur = {}
    for ln in lines:
        toks = [w.text for w in ln]
        while toks and toks[0].lower() in ("pin", "pins", "pin#", "pin:"):
            toks = toks[1:]
        pairs: List[Tuple[int, str]] = []
        # inline list: 1. Base 2. Collector 3. Emitter / 1 = G, 2 = D
        k = 0
        inline: List[Tuple[int, str]] = []
        while k < len(toks):
            n = _num(toks[k])
            j = k + 1
            if n is not None and j < len(toks) and toks[j] in ("=", "-", ":", "–"):
                j += 1
            if n is not None and j < len(toks) and _name_ok(toks[j]):
                inline.append((n, toks[j]))
                k = j + 1
                if k < len(toks) and toks[k].lower() == "pin":
                    k += 1
                continue
            k += 1
        if len(inline) >= 2 and len({n for n, _ in inline}) == len(inline) and len(toks) <= 4 * len(inline) + 2:
            pairs = inline
        elif len(toks) >= 2:
            n0, n1 = _num(toks[0]), _num(toks[1])
            if n0 is not None and _name_ok(toks[1]):
                pairs = [(n0, toks[1])]
            elif n0 is None and n1 is not None and _name_ok(toks[0]) and toks[0].lower() not in _STOP:
                pairs = [(n1, toks[0])]
                # TI style: "1IN- 2 2 I ..." -> the first number belongs to the first package column
        if pairs:
            for n, nm in pairs:
                if n in cur and cur[n] != nm:
                    close()
                cur[n] = nm
            gap = 0
        else:
            gap += 1
            if gap > 3:
                close()
    close()
    return out


def _from_drawing(words: List[Word], page: int) -> List[Candidate]:
    """Pin drawings: each small number takes the nearest name beside it (same baseline) or just above / below it."""
    nums = [(w, _num(w.text)) for w in words if w.upright and _NUM_RX.match(w.text.strip()) and not w.text.lower().startswith("pin")]
    nums = [(w, n) for w, n in nums if n is not None]
    names = [w for w in words if w.upright and _name_ok(w.text) and _num(w.text) is None]
    if len(nums) < 2 or not names:
        return []
    pairs = []
    for w, n in nums:
        s = max(w.size, 1.0)
        cx, cy = (w.x + w.x1) / 2, w.y + 0.35 * s
        for v in names:
            vs = max(v.size, 1.0)
            if abs(vs - s) > 0.6 * max(s, vs):
                continue
            vx, vy = (v.x + v.x1) / 2, v.y + 0.35 * vs
            dy = abs(vy - cy)
            if dy < 0.5 * s:                                       # beside it
                dx = v.x - w.x1 if v.x >= w.x1 else w.x - v.x1
                if -0.2 * s <= dx <= 6 * s:
                    pairs.append((max(dx, 0.0), w, n, v))
            elif abs(vx - cx) < 1.2 * s and dy < 2.6 * s:           # above or below it (transistor drawings)
                pairs.append((dy + 0.5 * s, w, n, v))
    pairs.sort(key=lambda p: p[0])
    used_num, used_name = set(), set()
    pins: Dict[int, str] = {}
    for _d, w, n, v in pairs:
        if id(w) in used_num or id(v) in used_name or n in pins:
            continue
        # nothing else (another number) in between on the same line
        pins[n] = v.text
        used_num.add(id(w))
        used_name.add(id(v))
    return [Candidate("drawing", page, pins)] if len(pins) >= 2 else []


def _best_for(n: int, cands: List[Candidate]) -> Tuple[Dict[str, str], List[str]]:
    """Labels {pad name: label} for an n-pin part and a few lines saying where they came from."""
    scored = []
    for c in cands:
        inside, extra = c.coverage(n)
        if inside < 2 or extra > max(2, inside):
            continue
        scored.append((inside - 0.6 * extra + (0.2 if c.kind == "table" else 0.0), c))
    scored.sort(key=lambda s: -s[0])
    if not scored:
        return {}, []
    votes: Dict[int, Counter] = defaultdict(Counter)
    for sc, c in scored[:12]:
        for k, v in c.pins.items():
            if 1 <= k <= n:
                votes[k][clean_label(v)] += sc
    best = scored[0][1]
    labels: Dict[str, str] = {}
    for k in range(1, n + 1):
        if k in best.pins:
            labels[str(k)] = clean_label(best.pins[k])
        elif votes.get(k):
            labels[str(k)] = votes[k].most_common(1)[0][0]
    agree = sum(1 for k in range(1, n + 1) if str(k) in labels and votes.get(k)
                and sum(1 for _s, c in scored if clean_label(c.pins.get(k, "")) == labels[str(k)]) >= 2)
    ev = ["Pin names from the %s on page %d (%d of %d pins)%s." % (
        "pin table" if best.kind == "table" else "pin drawing", best.page, sum(1 for k in best.pins if 1 <= k <= n), n,
        "; %d more found elsewhere" % (len(labels) - sum(1 for k in best.pins if 1 <= k <= n))
        if len(labels) > sum(1 for k in best.pins if 1 <= k <= n) else "")]
    if len(scored) > 1:
        ev.append("%d other place%s in the datasheet list pins; %d of the %d names agree with at least one of them."
                  % (len(scored) - 1, "" if len(scored) == 2 else "s", agree, len(labels)))
    return labels, ev


# --------------------------------------------------------------------------- the whole thing
class DatasheetResult:
    def __init__(self) -> None:
        self.name = ""
        self.pages = 0
        self.read_pages = 0
        self.words = 0
        self.packages: List[dict] = []
        self.labels: Dict[int, Dict[str, str]] = {}       # pin count -> labels
        self.evidence: Dict[int, List[str]] = {}
        self.warnings: List[str] = []
        self.candidates: List[Candidate] = []

    def best_key(self) -> Optional[str]:
        return self.packages[0]["key"] if self.packages else None

    def labels_for(self, key: str) -> Dict[str, str]:
        fp = footprint_for(key)
        if fp is None:
            return {}
        n = len(fp.pads)
        if n not in self.labels:
            self.labels[n], self.evidence[n] = _best_for(n, self.candidates)
        names = [p.name for p in fp.pads]
        return {k: v for k, v in self.labels[n].items() if k in names}

    def labels_text(self, key: str) -> str:
        fp = footprint_for(key)
        if fp is None:
            return ""
        lab = self.labels_for(key)
        return " ".join(lab.get(p.name, ".") for p in fp.pads)

    def footprint_choices(self) -> List[Tuple[str, str]]:
        """(key, label): the packages found first, then every library part with the same pin counts."""
        out = [(e["key"], e["label"]) for e in self.packages]
        seen = {k for k, _ in out}
        counts = {e["n"] for e in self.packages} or set(k for k in self.labels if self.labels[k]) or {8}
        for pid, d in sorted(library.BUILTIN.items()):
            if pid in seen or len(d.pads) not in counts or d.kind in ("strip", "antenna", "hole", "link", "pad"):
                continue
            if not pid.startswith(("DIP", "TO", "SMD_SO", "SMD_TO", "HDR_1x", "SIP")):
                continue
            out.append((pid, d.name))
            seen.add(pid)
        return out

    def report(self, key: Optional[str] = None) -> str:
        key = key or self.best_key() or ""
        fp = footprint_for(key) if key else None
        lines = ["Read %d of %d page%s, %d words." % (self.read_pages, self.pages, "" if self.pages == 1 else "s", self.words)]
        if self.packages:
            lines.append("Packages mentioned: " + "; ".join("%s (%dx)" % (e["said"], e["count"]) for e in self.packages[:6]) + ".")
        else:
            lines.append("No package name found: pick the footprint yourself.")
        if fp is not None:
            self.labels_for(key)
            lines += self.evidence.get(len(fp.pads), []) or ["No pin names found for a %d-pin part: type them yourself." % len(fp.pads)]
        lines += self.warnings
        return "\n".join(lines)


def _guess_name(words: List[Word], title: str, filename: str) -> str:
    first = [w for w in words if w.page <= 2]
    rx = re.compile(r"^[A-Z]{0,6}\d{2,6}[A-Z0-9\-/]{0,8}$|^[A-Z]{1,4}[\-]?\d{2,5}[A-Z]{0,4}$")
    best = None
    for w in first:
        t = w.text.strip(",;:()")
        if rx.match(t) and re.search(r"[A-Z]", t) and re.search(r"\d", t) and not re.match(r"^(?:TO|SOT|SOIC|DIP|PDIP|SO|REV|SLVS|SNOS|DS)\b", t):
            if best is None or w.size > best.size + 0.5:
                best = w
    if best is not None:
        return best.text.strip(",;:()")
    if title and len(title) < 60 and not re.match(r"(?i)untitled|microsoft|document|\S+\.(?:docx?|indd|pdf)$", title):
        return title
    base = re.sub(r"\.pdf$", "", filename or "", flags=re.I)
    return base[:40] or "Datasheet part"


def analyse(data: bytes, filename: str = "", progress: Optional[Callable[[int, int], None]] = None,
            max_pages: int = 40) -> DatasheetResult:
    """Read a datasheet PDF and guess its package and pin names. Raises PdfError for files it cannot open."""
    res = DatasheetResult()
    words, npages, title = read_words(data, max_pages=max_pages, progress=progress)
    res.pages, res.read_pages, res.words = npages, min(npages, max_pages), len(words)
    if npages > max_pages:
        res.warnings.append("Only the first %d pages were read (pin tables are nearly always near the front)." % max_pages)
    if len(words) < 20:
        res.warnings.append("Almost no text in this PDF: it is probably scanned pictures, which cannot be read. "
                            "Pick the footprint and type the pin names yourself.")
    by_page: Dict[int, List[Word]] = defaultdict(list)
    for w in words:
        by_page[w.page].append(w)
    pages_text = {p: " ".join(w.text for ln in _lines(ws) for w in ln) for p, ws in by_page.items()}
    res.packages = find_packages(pages_text)
    for p, ws in sorted(by_page.items()):
        res.candidates += _from_lines(_lines(ws), p)
        res.candidates += _from_drawing(ws, p)
    res.name = _guess_name(words, title, filename)
    if any(e["smd"] for e in res.packages) and any(not e["smd"] for e in res.packages):
        res.warnings.append("The datasheet covers several packages: pin numbers can differ between them, so check "
                            "the names against the drawing for the package you have.")
    return res


def make_part(key: str, labels_text: str, name: str, source: str = "") -> PartDef:
    """A copy of the chosen footprint with the pin labels and a new id, ready for ``library.save_user_part``."""
    fp = footprint_for(key)
    if fp is None:
        raise ValueError("Unknown footprint: %s" % key)
    part = copy.deepcopy(fp)
    name = (name or "").strip() or "Datasheet part"
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")[:24] or "PART"
    part.id = "DS_%s_%s" % (slug.upper(), fp.id)
    part.name = "%s (%s)" % (name, fp.name)
    toks = labels_text.replace(",", " ").split()
    part.labels = {p.name: clean_label(t) for p, t in zip(part.pads, toks) if t and t != "."}
    part.note = ("Made from a datasheet%s: pin names read by SoloTrace and checked by you. %s"
                 % ((" (%s)" % source) if source else "", fp.note)).strip()
    return part
