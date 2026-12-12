# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
"""Filleted pads (teardrops).

Where a trace leaves a pad, a wedge of copper widens the trace into the pad. On a home-etched
board this is worth having: the neck where a thin trace meets a pad is the place most likely to
be undercut by the etchant or to crack when the pad is drilled or soldered, and the wedge gives
the drill more copper round the hole.

The wedge is a four-sided polygon: two points on the pad, a little inside its edge on either side
of the trace, and the two edges of the trace a short way out. It is added only where it keeps the
board's clearance to every other net, so it never makes a board fail Check. It is copper of the
trace's net, so it is drawn, etched, burned by the laser and exported like any other copper.
Settings: ``Settings.fillets`` (on by default).
"""
from __future__ import annotations

import math
from typing import List

from .geom import Cap, Poly, bbox_gap, shape_dist

CENTRE_TOL = 0.35        # mm: a trace end this close to a pad centre starts at that pad
LENGTH = 0.5             # the wedge reaches this fraction of the pad's width beyond the pad edge
WIDTH = 0.9              # ... and is this fraction of the pad's width where it meets the pad


def _support(sh, c, d) -> float:
    """How far the shape reaches from c in direction d."""
    if sh.kind == "cap":
        a = (sh.x1 - c[0]) * d[0] + (sh.y1 - c[1]) * d[1]
        b = (sh.x2 - c[0]) * d[0] + (sh.y2 - c[1]) * d[1]
        return max(a, b) + sh.r
    return max((x - c[0]) * d[0] + (y - c[1]) * d[1] for x, y in sh.pts)


def pad_fillets(board, shapes: List) -> List:
    """The fillet polygons for the board's traces. ``shapes`` is the copper built so far."""
    clr = board.settings.clearance
    pads = {}
    for s in shapes:
        if s.tag and s.tag[0] == "pad" and len(s.tag) == 3 and s.net and not s.net.startswith("~"):
            pads.setdefault((s.tag[1], s.tag[2]), []).append(s)
    centres = []
    for (ref, name), shs in pads.items():
        try:
            c = board.pad_copper(ref, name)[2]
        except KeyError:
            continue
        centres.append((c, shs))
    if not centres:
        return []
    others = [s for s in shapes if s.net is not None]
    others += board.keepout_polys()
    out = []
    for ti, t in enumerate(board.traces):
        if len(t.points) < 2:
            continue
        for end in (0, 1):
            p0 = t.points[0] if end == 0 else t.points[-1]
            p1 = t.points[1] if end == 0 else t.points[-2]
            w = (t.widths[0] if end == 0 else t.widths[-1]) if t.widths else 0.8
            hit = None
            for c, shs in centres:
                if shs[0].net == t.net and abs(c[0] - p0[0]) <= CENTRE_TOL and abs(c[1] - p0[1]) <= CENTRE_TOL:
                    hit = (c, shs)
                    break
            if hit is None:
                continue
            c, shs = hit
            L = math.hypot(p1[0] - c[0], p1[1] - c[1])
            if L < 1e-6:
                continue
            u = ((p1[0] - c[0]) / L, (p1[1] - c[1]) / L)
            n = (-u[1], u[0])
            edge = max(_support(s, c, u) for s in shs)
            half = min(max(_support(s, c, n) for s in shs), max(_support(s, c, (-n[0], -n[1])) for s in shs))
            if half * 2 * WIDTH <= w * 1.05 or edge <= 0:
                continue                     # the trace is already as wide as the pad
            hw = half * WIDTH
            tip = min(edge + LENGTH * 2 * half, L)
            if tip <= edge + 0.1:
                continue
            # the pad-side points sit inside the pad, so the wedge joins it without a notch
            back = max(0.0, edge - hw)
            q = [(c[0] + u[0] * back + n[0] * hw, c[1] + u[1] * back + n[1] * hw),
                 (c[0] + u[0] * tip + n[0] * w / 2, c[1] + u[1] * tip + n[1] * w / 2),
                 (c[0] + u[0] * tip - n[0] * w / 2, c[1] + u[1] * tip - n[1] * w / 2),
                 (c[0] + u[0] * back - n[0] * hw, c[1] + u[1] * back - n[1] * hw)]
            poly = Poly(q, t.net, ("fillet", ti, end))
            bb = poly.bbox()
            ok = True
            for s in others:
                if s.net == t.net:
                    continue
                if bbox_gap(bb, s.bbox()) >= clr:
                    continue
                if shape_dist(poly, s) < clr - 1e-6:
                    ok = False
                    break
            if ok:
                # the wedge must also stay clear of the board edge
                e = board.settings.edge_clearance
                if min(x for x, _ in q) < e or min(y for _, y in q) < e or \
                        max(x for x, _ in q) > board.width - e or max(y for _, y in q) > board.height - e:
                    ok = False
            if ok:
                out.append(poly)
    return out
