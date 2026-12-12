// Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
// Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
// SoloTrace web UI, Schematic tab - WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
//
// Reads S.sch (the drawing, made by the server: symbols already turned and placed, in sheet units of
// 2.54 mm, y down) and draws it. Every edit is sent as a command; the server changes the drawing AND the
// board's connections and answers with the new picture. Nothing about connectivity is decided here.
"use strict";

const SC = {
  bg: "#0f1f2a", grid: "#1b3545", line: "#dfe9f0", wire: "#5fd38d", label: "#ffe08a", text: "#cfe3f0",
  pinNet: "#5fd38d", pinOpen: "#ff7a6b", nc: "#9fb3c0", sel: "#35d0ff", dash: "#f2e24a", ghost: "#9fe0ff", muted: "#7f97a6",
};
const sch = $("sch"), sctx = sch.getContext("2d");
const SV = { scale: 18, ox: 60, oy: 60 };
let stool = "select";               // select | wire | label | power | nc | place
let sw = null;                      // the wire being drawn: [[x, y], ...]
let sdrag = null;                   // {ref, x, y (origin), dx, dy, sx, sy, moved}
let sPan = null;
let sPtr = { x: 0, y: 0, sx: 0, sy: 0 };
let sRot = 0, sMirror = false;
let sLastArm = null;
let sSpace = false;

function sOn() { return !!(S && S.view === "schematic" && S.sch); }
function u2s(x, y) { return [SV.ox + x * SV.scale, SV.oy + y * SV.scale]; }
function s2u(sx, sy) { return [(sx - SV.ox) / SV.scale, (sy - SV.oy) / SV.scale]; }
function sEv(e) { const r = sch.getBoundingClientRect(); const sx = e.clientX - r.left, sy = e.clientY - r.top; const [x, y] = s2u(sx, sy); return { sx, sy, x, y }; }

function schResize() {
  const r = sch.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  sch.width = Math.max(1, Math.round(r.width * dpr)); sch.height = Math.max(1, Math.round(r.height * dpr));
  sctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  if (sOn()) schDraw();
}
window.addEventListener("resize", schResize);

function schFit() {
  if (!sOn()) return;
  const b = [1e9, 1e9, -1e9, -1e9];
  const add = (x, y) => { b[0] = Math.min(b[0], x); b[1] = Math.min(b[1], y); b[2] = Math.max(b[2], x); b[3] = Math.max(b[3], y); };
  for (const s of S.sch.symbols) { add(s.bbox[0], s.bbox[1] - 1.5); add(s.bbox[2], s.bbox[3] + 0.5); }
  for (const w of S.sch.wires) for (const p of w) add(p[0], p[1]);
  for (const l of S.sch.labels) { add(l.x, l.y - 1); add(l.x + 4, l.y); }
  if (b[0] > b[2]) { b[0] = 0; b[1] = 0; b[2] = 40; b[3] = 24; }
  const cw = Math.max(100, sch.clientWidth), ch = Math.max(100, sch.clientHeight);
  SV.scale = Math.max(6, Math.min(40, Math.min((cw - 60) / (b[2] - b[0] + 2), (ch - 60) / (b[3] - b[1] + 2))));
  SV.ox = (cw - (b[2] - b[0]) * SV.scale) / 2 - b[0] * SV.scale;
  SV.oy = (ch - (b[3] - b[1]) * SV.scale) / 2 - b[1] * SV.scale;
  schDraw();
}

// ------------------------------------------------------------------ chrome: tabs, tool bar, which canvas shows
function schChrome() {
  const on = !!(S && S.view === "schematic" && S.show_schematic);
  const was = !sch.hidden;
  $("views").hidden = !(S && S.show_schematic);
  sch.hidden = !on; canvas.hidden = on;
  $("tools").hidden = on; $("sch-tools").hidden = !on; $("hovernet").hidden = on;
  document.querySelectorAll(".view").forEach(b => b.classList.toggle("active", b.dataset.view === (on ? "schematic" : "layout")));
  if (!on) { sw = null; sdrag = null; if (was) { resize(); fit(); } return; }
  if (!was) schResize();
  if (S.armed && S.armed !== sLastArm) { stool = "place"; sRot = 0; sMirror = false; }
  if (!S.armed && stool === "place") stool = "select";
  sLastArm = S.armed;
  document.querySelectorAll(".stool").forEach(b => b.classList.toggle("active", b.dataset.stool === stool));
  if (S.sch.fit) setTimeout(schFit, 0);
}
document.querySelectorAll(".view").forEach(b => { b.onclick = () => api("set_view", { view: b.dataset.view }); });
document.querySelectorAll(".stool").forEach(b => { b.onclick = () => setStool(b.dataset.stool); });
function setStool(t) {
  stool = t; sw = null; $("sch-input").hidden = true;
  if (S && S.armed && t !== "place") api("escape");
  document.querySelectorAll(".stool").forEach(b => b.classList.toggle("active", b.dataset.stool === stool));
  const hint = { select: "Select: click a symbol, wire or label; drag a symbol to move it (its wires follow); double-click a symbol to type its value.",
    wire: "Wire: click a pin, click corners, click another pin to finish (double-click or Enter also finish, Esc cancels).",
    label: "Label: click a spot on a wire or pin, type a net name. Every label with the same name is one net.",
    power: "Power: click a spot on a wire or pin, type GND, 5V, 3V3 ... Same name = same net.",
    nc: "No-connect: click a pin that is left open on purpose.", place: "Place: click the sheet to drop the part. R turns it, M mirrors it, Esc stops." }[t];
  setStatus(hint || "");
  schDraw();
}

// ------------------------------------------------------------------ hit tests (sheet units)
function allPins() {
  const out = [];
  for (const s of S.sch.symbols) for (const k in s.pins) out.push({ ref: s.ref, pad: k, x: s.pins[k][0], y: s.pins[k][1] });
  return out;
}
function pinNear(x, y, r) {
  let best = null, bd = r;
  for (const p of allPins()) { const d = Math.hypot(p.x - x, p.y - y); if (d < bd) { bd = d; best = p; } }
  return best;
}
function distSeg(px, py, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
  let t = l2 ? ((px - a[0]) * dx + (py - a[1]) * dy) / l2 : 0; t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy));
}
function wireAt(x, y) {
  let best = -1, bd = 0.4;
  S.sch.wires.forEach((w, i) => { for (let k = 0; k + 1 < w.length; k++) { const d = distSeg(x, y, w[k], w[k + 1]); if (d < bd) { bd = d; best = i; } } });
  return best;
}
function labelAt(x, y) {
  let best = -1, bd = 1e9;
  S.sch.labels.forEach((l, i) => {
    const d0 = l.dir || (l.kind === "power" ? (/^(GND|AGND|DGND|VSS|0V)$/i.test(l.net) ? [0, 1] : [0, -1]) : [1, 0]);
    const w = 0.55 * l.net.length * 0.75 + 0.8, cx = l.x + d0[0] * (0.5 + w / 2), cy = l.y + d0[1] * (0.5 + w / 2);
    const near = Math.hypot(x - l.x, y - l.y) < 0.6 || (Math.abs(x - cx) <= (d0[0] ? w / 2 : w / 2) + 0.2 && Math.abs(y - cy) <= (d0[0] ? 0.6 : w / 2) + 0.2);
    if (near) { const d = Math.hypot(x - l.x, y - l.y); if (d < bd) { bd = d; best = i; } }
  });
  return best;
}
function symAt(x, y) {
  let best = null, ba = 1e9;
  for (const s of S.sch.symbols) {
    const b = s.bbox;
    if (x >= b[0] - 0.4 && x <= b[2] + 0.4 && y >= b[1] - 0.4 && y <= b[3] + 0.4) { const a = (b[2] - b[0] + 1) * (b[3] - b[1] + 1); if (a < ba) { ba = a; best = s; } }
  }
  return best;
}
function onSomething(p) {          // does a wire that ends here join something (so it should finish)?
  if (pinNear(p[0], p[1], 0.05)) return true;
  if (S.sch.labels.some(l => l.x === p[0] && l.y === p[1])) return true;
  for (const w of S.sch.wires) {
    for (const v of w) if (v[0] === p[0] && v[1] === p[1]) return true;
    for (let k = 0; k + 1 < w.length; k++) if (distSeg(p[0], p[1], w[k], w[k + 1]) < 1e-6) return true;
  }
  return false;
}
function snapPt(x, y) {
  const pn = pinNear(x, y, 0.6);
  if (pn) return [pn.x, pn.y];
  return [Math.round(x), Math.round(y)];
}
function corner(a, b) {
  if (a[0] === b[0] || a[1] === b[1]) return null;
  return Math.abs(b[0] - a[0]) >= Math.abs(b[1] - a[1]) ? [b[0], a[1]] : [a[0], b[1]];
}

// ------------------------------------------------------------------ drawing
function schDraw() {
  if (!sOn()) return;
  const c = sctx, W = sch.clientWidth, H = sch.clientHeight;
  c.fillStyle = SC.bg; c.fillRect(0, 0, W, H);
  // grid
  const step = SV.scale >= 14 ? 1 : 5;
  if (SV.scale * step >= 6) {
    c.fillStyle = SC.grid;
    const [x0, y0] = s2u(0, 0), [x1, y1] = s2u(W, H);
    for (let gx = Math.ceil(x0 / step) * step; gx <= x1; gx += step) for (let gy = Math.ceil(y0 / step) * step; gy <= y1; gy += step) { const [sx, sy] = u2s(gx, gy); c.fillRect(sx - 1, sy - 1, 2, 2); }
  }
  const sc = SV.scale;
  c.lineJoin = "round"; c.lineCap = "round";
  // board-only connections: dashed
  c.setLineDash([5, 4]); c.strokeStyle = SC.dash; c.lineWidth = 1.2; c.fillStyle = SC.dash; c.font = Math.max(9, sc * 0.55) + "px sans-serif";
  for (const u of S.sch.undrawn) {
    const [ax, ay] = u2s(u.a[0], u.a[1]), [bx, by] = u2s(u.b[0], u.b[1]);
    c.beginPath(); c.moveTo(ax, ay); c.lineTo(bx, by); c.stroke();
    c.textAlign = "center"; c.textBaseline = "bottom"; c.fillText(u.net, (ax + bx) / 2, (ay + by) / 2 - 2);
  }
  c.setLineDash([]);
  // wires
  S.sch.wires.forEach((w, i) => {
    c.strokeStyle = i === S.sch.sel_wire ? SC.sel : SC.wire; c.lineWidth = i === S.sch.sel_wire ? 3 : 1.8;
    c.beginPath(); w.forEach((p, k) => { const [sx, sy] = u2s(p[0], p[1]); if (k) c.lineTo(sx, sy); else c.moveTo(sx, sy); }); c.stroke();
  });
  drawJunctions(c);
  // symbols
  for (const s of S.sch.symbols) drawSymbol(c, s, 0, 0);
  // labels
  S.sch.labels.forEach((l, i) => drawLabel(c, l, i === S.sch.sel_label));
  // overlays
  if (sdrag && sdrag.moved) { const s = S.sch.symbols.find(q => q.ref === sdrag.ref); if (s) { c.globalAlpha = 0.6; drawSymbol(c, s, sdrag.dx, sdrag.dy, SC.ghost); c.globalAlpha = 1; } }
  if (sw && sw.length) drawWirePreview(c);
  if (stool === "wire" || stool === "nc") {
    const pn = pinNear(sPtr.x, sPtr.y, 0.6);
    if (pn) { const [sx, sy] = u2s(pn.x, pn.y); c.strokeStyle = SC.pinNet; c.lineWidth = 2; c.beginPath(); c.arc(sx, sy, Math.max(6, sc * 0.4), 0, 7); c.stroke(); }
  }
  if (stool === "place" && S.armed) {
    const [gx, gy] = [Math.round(sPtr.x), Math.round(sPtr.y)], [sx, sy] = u2s(gx, gy);
    c.strokeStyle = SC.ghost; c.setLineDash([4, 3]); c.lineWidth = 1.5; c.strokeRect(sx, sy - sc, sc * 4, sc * 2); c.setLineDash([]);
    c.fillStyle = SC.ghost; c.textAlign = "left"; c.textBaseline = "top"; c.font = Math.max(10, sc * 0.6) + "px sans-serif"; c.fillText("click to place " + (S.armed || ""), sx + 4, sy + sc + 3);
  }
  if (!S.sch.symbols.length) {
    c.fillStyle = SC.muted; c.textAlign = "center"; c.textBaseline = "middle"; c.font = "15px sans-serif";
    c.fillText("Empty sheet. Pick a part on the left and click here to place its symbol, then join pins with Wire.", W / 2, H / 2);
  }
}
function drawJunctions(c) {
  const dots = new Set();
  const ends = [];
  for (const w of S.sch.wires) { ends.push(w[0], w[w.length - 1]); }
  for (const p of ends) {
    let n = 0;
    for (const w of S.sch.wires) {
      for (let k = 0; k + 1 < w.length; k++) {
        const a = w[k], b = w[k + 1];
        if (distSeg(p[0], p[1], a, b) < 1e-6) n++;
      }
    }
    if (n >= 2 || (n >= 1 && S.sch.labels.some(l => l.x === p[0] && l.y === p[1]))) dots.add(p[0] + "," + p[1]);
  }
  const cnt = new Map();
  for (const w of S.sch.wires) for (const v of w) { const k = v[0] + "," + v[1]; cnt.set(k, (cnt.get(k) || 0) + 1); }
  for (const [k, n] of cnt) if (n >= 3) dots.add(k);
  S.sch.wires.forEach(w => { for (const p of [w[0], w[w.length - 1]]) { if (pinNear(p[0], p[1], 0.01) === null) { let m = 0; for (const w2 of S.sch.wires) for (let k = 0; k + 1 < w2.length; k++) if (distSeg(p[0], p[1], w2[k], w2[k + 1]) < 1e-6) m++; if (m >= 2) dots.add(p[0] + "," + p[1]); } } });
  c.fillStyle = SC.wire;
  for (const k of dots) { const [x, y] = k.split(",").map(Number); const [sx, sy] = u2s(x, y); c.beginPath(); c.arc(sx, sy, Math.max(3, SV.scale * 0.17), 0, 7); c.fill(); }
}
function drawSymbol(c, s, dx, dy, colour) {
  const sc = SV.scale;
  const col = colour || (s.sel ? SC.sel : SC.line);
  c.strokeStyle = col; c.lineWidth = s.sel ? 2.4 : 1.6;
  for (const sh of s.shapes) {
    const k = sh[0];
    if (k === "l" || k === "p") {
      c.beginPath(); sh[1].forEach((p, i) => { const [sx, sy] = u2s(p[0] + dx, p[1] + dy); if (i) c.lineTo(sx, sy); else c.moveTo(sx, sy); });
      if (k === "p") { c.closePath(); if (sh[2]) { c.fillStyle = col; c.fill(); } }
      c.stroke();
    } else if (k === "c") {
      const [sx, sy] = u2s(sh[1] + dx, sh[2] + dy); c.beginPath(); c.arc(sx, sy, sh[3] * sc, 0, 7); if (sh[4]) { c.fillStyle = col; c.fill(); } c.stroke();
    } else {
      const [sx, sy] = u2s(sh[1] + dx, sh[2] + dy);
      c.font = Math.max(8, sh[5] * sc) + "px sans-serif"; c.textAlign = sh[4] === "l" ? "left" : sh[4] === "r" ? "right" : "center"; c.textBaseline = "middle";
      c.fillStyle = sh[6] === "ref" ? (s.sel ? SC.sel : SC.label) : sh[6] === "num" ? SC.muted : SC.text;
      c.fillText(sh[3], sx, sy);
    }
  }
  for (const k in s.pins) {
    const [sx, sy] = u2s(s.pins[k][0] + dx, s.pins[k][1] + dy), st = s.pinstate[k];
    if (st === "nc") { const r = sc * 0.22; c.strokeStyle = SC.nc; c.lineWidth = 1.6; c.beginPath(); c.moveTo(sx - r, sy - r); c.lineTo(sx + r, sy + r); c.moveTo(sx + r, sy - r); c.lineTo(sx - r, sy + r); c.stroke(); }
    else { c.fillStyle = st === "net" ? SC.pinNet : SC.pinOpen; c.beginPath(); c.arc(sx, sy, Math.max(2.2, sc * 0.1), 0, 7); c.fill(); }
  }
}
function textAt(c, text, x, y, ux, uy) {       // text just beyond (x, y) in direction u
  c.textAlign = ux > 0 ? "left" : ux < 0 ? "right" : "center";
  c.textBaseline = ux !== 0 ? "middle" : (uy > 0 ? "top" : "bottom");
  c.fillText(text, x, y);
}
function drawLabel(c, l, sel) {
  const sc = SV.scale, [sx, sy] = u2s(l.x, l.y);
  const col = sel ? SC.sel : SC.label;
  c.strokeStyle = col; c.fillStyle = col; c.lineWidth = 1.6;
  c.font = "600 " + Math.max(9, sc * 0.65) + "px sans-serif";
  const gnd = /^(GND|AGND|DGND|VSS|0V)$/i.test(l.net);
  const d = l.dir || (l.kind === "power" ? (gnd ? [0, 1] : [0, -1]) : [1, 0]);
  const ux = d[0], uy = d[1], vx = -uy, vy = ux;
  const P = (a, b) => [sx + (ux * a + vx * b) * sc, sy + (uy * a + vy * b) * sc];
  c.beginPath();
  if (l.kind === "power") {
    let q = P(0, 0); c.moveTo(q[0], q[1]); q = P(0.7, 0); c.lineTo(q[0], q[1]);
    if (gnd) {
      for (const [o, w] of [[0.7, 0.55], [0.95, 0.35], [1.2, 0.15]]) { let a = P(o, -w), b = P(o, w); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); }
      c.stroke(); const t = P(1.55, 0); textAt(c, l.net, t[0], t[1], ux, uy);
    } else {
      let a = P(0.7, -0.5), b = P(0.7, 0.5); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]);
      c.stroke(); const t = P(1.0, 0); textAt(c, l.net, t[0], t[1], ux, uy);
    }
  } else {
    // a net flag: a short stub and the name in a box beyond it
    let q = P(0, 0); c.moveTo(q[0], q[1]); q = P(0.5, 0); c.lineTo(q[0], q[1]); c.stroke();
    const w = c.measureText(l.net).width + 8, h = sc * 0.8;
    const o = P(0.5, 0);
    let bx = ux > 0 ? o[0] : ux < 0 ? o[0] - w : o[0] - w / 2, by = uy > 0 ? o[1] : uy < 0 ? o[1] - h : o[1] - h / 2;
    c.strokeRect(bx, by, w, h);
    c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(l.net, bx + w / 2, by + h / 2 + 1);
  }
}
function drawWirePreview(c) {
  const cur = snapPt(sPtr.x, sPtr.y), last = sw[sw.length - 1];
  const pts = sw.slice(); const k = corner(last, cur); if (k) pts.push(k); pts.push(cur);
  c.strokeStyle = SC.dash; c.lineWidth = 1.8; c.setLineDash([6, 3]);
  c.beginPath(); pts.forEach((p, i) => { const [sx, sy] = u2s(p[0], p[1]); if (i) c.lineTo(sx, sy); else c.moveTo(sx, sy); }); c.stroke(); c.setLineDash([]);
}

// ------------------------------------------------------------------ mouse
sch.addEventListener("contextmenu", e => e.preventDefault());
sch.addEventListener("wheel", e => {
  if (!sOn()) return; e.preventDefault();
  const p = sEv(e), f = e.deltaY < 0 ? 1.15 : 1 / 1.15, ns = Math.min(60, Math.max(4, SV.scale * f));
  SV.ox = p.sx - p.x * ns; SV.oy = p.sy - p.y * ns; SV.scale = ns; schDraw();
}, { passive: false });
sch.addEventListener("mousedown", e => {
  if (!sOn()) return;
  sch.focus(); closePopup();
  const p = sEv(e);
  if (e.button === 1 || e.button === 2 || (e.button === 0 && sSpace)) { sPan = { sx: p.sx, sy: p.sy, ox: SV.ox, oy: SV.oy }; return; }
  if (e.button !== 0) return;
  if (stool === "select") {
    const li = labelAt(p.x, p.y);
    if (li >= 0) { api("sch_select", { kind: "label", index: li }); return; }
    const sym = symAt(p.x, p.y);
    if (sym) { const s0 = S.sch.symbols.find(q => q.ref === sym.ref); sdrag = { ref: sym.ref, x: s0.x, y: s0.y, dx: 0, dy: 0, sx: p.sx, sy: p.sy, moved: false }; api("sch_select", { kind: "part", ref: sym.ref }); return; }
    const wi = wireAt(p.x, p.y);
    if (wi >= 0) { api("sch_select", { kind: "wire", index: wi }); return; }
    api("sch_select", { kind: "none" });
  } else if (stool === "wire") {
    const q = snapPt(p.x, p.y);
    if (!sw) { sw = [q]; schDraw(); return; }
    const last = sw[sw.length - 1], k = corner(last, q);
    if (k) sw.push(k);
    if (q[0] !== last[0] || q[1] !== last[1]) sw.push(q);
    if (onSomething(q) && sw.length >= 2) commitWire(); else schDraw();
  } else if (stool === "label" || stool === "power") {
    const q = snapPt(p.x, p.y), [sx, sy] = u2s(q[0], q[1]);
    const inp = $("sch-input");
    inp.dataset.x = q[0]; inp.dataset.y = q[1]; inp.dataset.kind = stool === "power" ? "power" : "net";
    inp.value = stool === "power" ? "GND" : ""; inp.style.left = Math.min(sx + 8, sch.clientWidth - 150) + "px"; inp.style.top = (sy + 8) + "px"; inp.hidden = false; setTimeout(() => { inp.focus(); inp.select(); }, 0);
  } else if (stool === "nc") {
    const pn = pinNear(p.x, p.y, 0.7);
    if (pn) api("sch_noconnect", { pin: pn.ref + "." + pn.pad });
  } else if (stool === "place" && S.armed) {
    api("sch_add", { pid: S.armed, x: Math.round(p.x), y: Math.round(p.y), rot: sRot, mirror: sMirror });
  }
});
window.addEventListener("mousemove", e => {
  if (!sOn() || sch.hidden) return;
  const p = sEv(e);
  sPtr = p;
  if (sPan) { SV.ox = sPan.ox + (p.sx - sPan.sx); SV.oy = sPan.oy + (p.sy - sPan.sy); schDraw(); return; }
  if (sdrag) {
    const dx = Math.round((p.sx - sdrag.sx) / SV.scale), dy = Math.round((p.sy - sdrag.sy) / SV.scale);
    if (dx || dy || sdrag.moved) { sdrag.dx = dx; sdrag.dy = dy; sdrag.moved = true; }
  }
  const r = sch.getBoundingClientRect();
  $("cursor").textContent = (p.sx >= 0 && p.sy >= 0 && p.sx <= r.width && p.sy <= r.height) ? "sheet " + Math.round(p.x) + ", " + Math.round(p.y) : "";
  schDraw();
});
window.addEventListener("mouseup", async e => {
  if (!sOn()) return;
  if (sPan) { sPan = null; return; }
  if (sdrag) {
    const d = sdrag; sdrag = null;
    if (d.moved && (d.dx || d.dy)) await api("sch_move", { ref: d.ref, x: d.x + d.dx, y: d.y + d.dy });
    else schDraw();
  }
});
sch.addEventListener("dblclick", e => {
  if (!sOn()) return;
  if (sw && sw.length >= 2) { commitWire(); return; }
  if (stool === "select") { const p = sEv(e), sym = symAt(p.x, p.y); if (sym) api("focus_value", { ref: sym.ref }); }
});
function commitWire() {
  const pts = sw; sw = null;
  const out = []; for (const p of pts) if (!out.length || out[out.length - 1][0] !== p[0] || out[out.length - 1][1] !== p[1]) out.push(p);
  if (out.length >= 2) api("sch_wire", { pts: out }); else schDraw();
}
$("sch-input").addEventListener("keydown", e => {
  const inp = $("sch-input");
  if (e.key === "Enter") { e.preventDefault(); const net = inp.value.trim(); inp.hidden = true; if (net) api("sch_label", { x: +inp.dataset.x, y: +inp.dataset.y, net, kind: inp.dataset.kind }); sch.focus(); }
  else if (e.key === "Escape") { e.preventDefault(); inp.hidden = true; sch.focus(); }
  e.stopPropagation();
});
function schNetNames() {
  const names = new Set(["GND", "VCC", "5V", "3V3", "VIN", "9V", "12V"]);
  if (S && S.sch) for (const l of S.sch.labels) names.add(l.net);
  return names;
}
$("sch-input").addEventListener("focus", () => { $("sch-nets").innerHTML = [...schNetNames()].map(n => '<option value="' + n.replace(/"/g, "") + '">').join(""); });

// ------------------------------------------------------------------ keys (called from app.js first)
function schKey(e) {
  if (!S || S.view !== "schematic") return false;
  const k = e.key, ctrl = e.ctrlKey || e.metaKey, kl = k.toLowerCase();
  if (ctrl) return false;
  const sel = S.sch.symbols.find(s => s.sel);
  const tools = { s: "select", w: "wire", l: "label", p: "power", x: "nc" };
  if (tools[kl]) { setStool(tools[kl]); return true; }
  if (k === "Escape") { if (sw) { sw = null; schDraw(); } else { setStool("select"); api("escape"); } return true; }
  if (k === "Enter") { if (sw && sw.length >= 2) commitWire(); return true; }
  if (k === "Delete" || k === "Backspace") { if (sw && sw.length > 1) { sw.pop(); schDraw(); } else api("delete"); return true; }
  if (kl === "r") { if (stool === "place") { sRot = (sRot + 90) % 360; } else if (sel) api("sch_turn", { ref: sel.ref, what: "rot" }); return true; }
  if (kl === "m") { if (stool === "place") { sMirror = !sMirror; } else if (sel) api("sch_turn", { ref: sel.ref, what: "mirror" }); return true; }
  if (kl === "f") { schFit(); return true; }
  if (k === " ") { sSpace = true; return true; }
  return false;
}
document.addEventListener("keyup", e => { if (e.key === " ") sSpace = false; });
