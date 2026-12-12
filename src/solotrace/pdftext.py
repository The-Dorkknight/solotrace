# SoloTrace - easy single-sided through-hole PCB designer
# Required Notice: Copyright Matthew Armstrong (https://github.com/The-Dorkknight)
# Licensed under the PolyForm Noncommercial License 1.0.0. No warranty.
# WORK IN PROGRESS: MANY FEATURES MAY BE BROKEN
"""A small PDF text reader in plain Python (no add-ons), made for datasheets.

It finds every object in the file (also inside object streams), decodes the usual stream filters,
walks the pages, runs each page's content stream (and the forms it draws) and returns every word with
its position, size and page. It understands simple fonts (WinAnsi, MacRoman, Differences, Type 3)
and composite fonts (Identity-H with a ToUnicode map), and files protected with the standard
security handler and an EMPTY user password (RC4, AES-128, AES-256: the "can open, cannot copy"
datasheets). It does not render anything, read pictures (a scanned datasheet has no text to find)
or check signatures. Damaged files are read as far as possible.

Everything is lazy: a stream is decoded the first time it is needed, so the pictures in a datasheet
are never touched.
"""
from __future__ import annotations

import hashlib
import math
import re
import struct
import zlib
from typing import Callable, Dict, List, Optional, Tuple


class PdfError(Exception):
    pass


class Ref:
    __slots__ = ("num", "gen")

    def __init__(self, num: int, gen: int) -> None:
        self.num, self.gen = num, gen

    def __repr__(self) -> str:
        return "Ref(%d,%d)" % (self.num, self.gen)


class Name(str):
    pass


class Op(str):
    """A content-stream operator (Tj, cm, BT ...)."""


class Stream:
    __slots__ = ("dict", "raw", "num", "gen", "_data")

    def __init__(self, d: dict, raw: bytes, num: int = 0, gen: int = 0) -> None:
        self.dict, self.raw, self.num, self.gen, self._data = d, raw, num, gen, None


# ---------------------------------------------------------------------------- lexer
_WS = b" \t\r\n\x0c\x00"
_DELIM = b"()<>[]{}/%"
_NUM = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)")
_REG = re.compile(rb"[^ \t\r\n\x0c\x00()<>\[\]{}/%]+")
_ESC = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41, ord("\\"): 92}


class Lexer:
    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.d, self.i, self.n = data, pos, len(data)

    def skip(self) -> None:
        d, n = self.d, self.n
        i = self.i
        while i < n:
            c = d[i]
            if c in _WS:
                i += 1
            elif c == 37:              # % comment
                while i < n and d[i] not in b"\r\n":
                    i += 1
            else:
                break
        self.i = i

    def token(self):
        """The next token: a number, Name, bytes (a string), Op, or one of '[' ']' '<<' '>>' '{' '}'. None at the end."""
        self.skip()
        d, i, n = self.d, self.i, self.n
        if i >= n:
            return None
        c = d[i]
        if c == 47:                    # /Name
            m = _REG.match(d, i + 1)
            s = m.group(0) if m else b""
            self.i = i + 1 + len(s)
            if b"#" in s:
                s = re.sub(rb"#([0-9A-Fa-f]{2})", lambda mm: bytes([int(mm.group(1), 16)]), s)
            return Name(s.decode("latin-1"))
        if c == 40:                    # (string)
            return self._lit()
        if c == 60:
            if i + 1 < n and d[i + 1] == 60:
                self.i = i + 2
                return "<<"
            j = d.find(b">", i)
            if j < 0:
                j = n
            h = re.sub(rb"[^0-9A-Fa-f]", b"", d[i + 1:j])
            if len(h) % 2:
                h += b"0"
            self.i = j + 1
            return bytes.fromhex(h.decode("ascii"))
        if c == 62:
            self.i = i + (2 if i + 1 < n and d[i + 1] == 62 else 1)
            return ">>"
        if c in b"[]{}":
            self.i = i + 1
            return chr(c)
        if c == 41:                    # stray ')'
            self.i = i + 1
            return self.token()
        m = _REG.match(d, i)
        if not m:
            self.i = i + 1
            return self.token()
        s = m.group(0)
        self.i = i + len(s)
        if _NUM.fullmatch(s):
            try:
                return float(s) if (b"." in s) else int(s)
            except ValueError:
                return 0
        return Op(s.decode("latin-1"))

    def _lit(self) -> bytes:
        d, n = self.d, self.n
        i = self.i + 1
        depth = 1
        out = bytearray()
        while i < n:
            c = d[i]
            if c == 92:                # backslash
                i += 1
                if i >= n:
                    break
                c = d[i]
                if c in _ESC:
                    out.append(_ESC[c])
                    i += 1
                elif 48 <= c <= 55:
                    j = i
                    while j < n and j < i + 3 and 48 <= d[j] <= 55:
                        j += 1
                    out.append(int(d[i:j], 8) & 255)
                    i = j
                elif c == 13:
                    i += 2 if i + 1 < n and d[i + 1] == 10 else 1
                elif c == 10:
                    i += 1
                else:
                    out.append(c)
                    i += 1
                continue
            if c == 40:
                depth += 1
            elif c == 41:
                depth -= 1
                if depth == 0:
                    i += 1
                    break
            out.append(c)
            i += 1
        self.i = i
        return bytes(out)


def parse_object(lx: Lexer, tok=None):
    """One PDF object from the lexer (numbers followed by 'R' become a Ref)."""
    t = lx.token() if tok is None else tok
    if t == "<<":
        d: dict = {}
        while True:
            k = lx.token()
            if k is None or k == ">>":
                return d
            if not isinstance(k, Name):
                continue
            d[str(k)] = parse_object(lx)
    if t == "[":
        arr: list = []
        while True:
            k = lx.token()
            if k is None or k == "]":
                return arr
            arr.append(parse_object(lx, k))
    if isinstance(t, int):
        save = lx.i
        t2 = lx.token()
        if isinstance(t2, int):
            t3 = lx.token()
            if t3 == "R":
                return Ref(t, t2)
        lx.i = save
        return t
    if isinstance(t, Op):
        if t == "true":
            return True
        if t == "false":
            return False
        if t == "null":
            return None
    return t


# ---------------------------------------------------------------------------- filters
def _png_predict(data: bytes, cols: int, colors: int = 1, bpc: int = 8) -> bytes:
    bpp = max(1, colors * bpc // 8)
    row = (cols * colors * bpc + 7) // 8
    out = bytearray()
    prev = bytearray(row)
    i = 0
    while i + 1 + row <= len(data) + 1 and i < len(data):
        ft = data[i]
        cur = bytearray(data[i + 1:i + 1 + row].ljust(row, b"\0"))
        for k in range(row):
            a = cur[k - bpp] if k >= bpp else 0
            b = prev[k]
            c = prev[k - bpp] if k >= bpp else 0
            if ft == 1:
                cur[k] = (cur[k] + a) & 255
            elif ft == 2:
                cur[k] = (cur[k] + b) & 255
            elif ft == 3:
                cur[k] = (cur[k] + ((a + b) >> 1)) & 255
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                cur[k] = (cur[k] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        out += cur
        prev = cur
        i += 1 + row
    return bytes(out)


def _flate(data: bytes) -> bytes:
    try:
        return zlib.decompress(data)
    except zlib.error:
        d = zlib.decompressobj()
        try:
            return d.decompress(data)
        except zlib.error:
            try:
                return zlib.decompressobj(-15).decompress(data[2:])
            except zlib.error:
                return b""


def _a85(data: bytes) -> bytes:
    data = re.sub(rb"\s", b"", data)
    if data.startswith(b"<~"):
        data = data[2:]
    e = data.find(b"~>")
    if e >= 0:
        data = data[:e]
    out = bytearray()
    grp: List[int] = []
    for c in data:
        if c == 122 and not grp:         # 'z'
            out += b"\0\0\0\0"
            continue
        if 33 <= c <= 117:
            grp.append(c - 33)
            if len(grp) == 5:
                v = 0
                for g in grp:
                    v = v * 85 + g
                out += struct.pack(">I", v & 0xFFFFFFFF)
                grp = []
    if grp:
        k = len(grp)
        grp += [84] * (5 - k)
        v = 0
        for g in grp:
            v = v * 85 + g
        out += struct.pack(">I", v & 0xFFFFFFFF)[:k - 1]
    return bytes(out)


def _lzw(data: bytes, early: int = 1) -> bytes:
    out = bytearray()
    table = [bytes([i]) for i in range(256)] + [b"", b""]
    bits, buf, nb, prev = 9, 0, 0, None
    for c in data:
        buf = (buf << 8) | c
        nb += 8
        while nb >= bits:
            nb -= bits
            code = (buf >> nb) & ((1 << bits) - 1)
            if code == 256:
                table = table[:258]
                bits, prev = 9, None
                continue
            if code == 257:
                return bytes(out)
            if prev is None:
                ent = table[code] if code < len(table) else b""
            elif code < len(table):
                ent = table[code]
                table.append(prev + ent[:1])
            else:
                ent = prev + prev[:1]
                table.append(ent)
            out += ent
            prev = ent
            if len(table) + early >= (1 << bits) and bits < 12:
                bits += 1
    return bytes(out)


def _rle(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        n = data[i]
        if n == 128:
            break
        if n < 128:
            out += data[i + 1:i + 2 + n]
            i += 2 + n
        else:
            out += data[i + 1:i + 2] * (257 - n)
            i += 2
    return bytes(out)


# ---------------------------------------------------------------------------- AES / RC4 (decrypt only what is read)
def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i], s[j] = s[j], s[i]
    out = bytearray(len(data))
    i = j = 0
    for k, c in enumerate(data):
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        out[k] = c ^ s[(s[i] + s[j]) & 255]
    return bytes(out)


def _aes_tables():
    exp, log = [0] * 256, [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x ^= ((x << 1) ^ (0x1B if x & 0x80 else 0)) & 0xFF      # times 3
    sbox = [0] * 256
    for a in range(256):
        q = exp[(255 - log[a]) % 255] if a else 0
        r = q
        for k in range(1, 5):
            r ^= ((q << k) | (q >> (8 - k))) & 0xFF
        sbox[a] = r ^ 0x63
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    return sbox, inv


_SBOX, _INV = _aes_tables()


def _xt(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _mul(a: int, b: int) -> int:
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


_M9 = [_mul(i, 9) for i in range(256)]
_M11 = [_mul(i, 11) for i in range(256)]
_M13 = [_mul(i, 13) for i in range(256)]
_M14 = [_mul(i, 14) for i in range(256)]
_M2 = [_mul(i, 2) for i in range(256)]
_M3 = [_mul(i, 3) for i in range(256)]


def _expand(key: bytes) -> List[List[int]]:
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= rcon
            rcon = _xt(rcon)
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([a ^ b for a, b in zip(w[i - nk], t)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(nr + 1)]


def _aes_dec_block(rk, blk: bytes) -> bytes:
    nr = len(rk) - 1
    s = [a ^ b for a, b in zip(blk, rk[nr])]
    for r in range(nr - 1, -1, -1):
        s = [s[((i // 4 - i % 4) % 4) * 4 + i % 4] for i in range(16)]
        s = [_INV[b] for b in s]
        s = [a ^ b for a, b in zip(s, rk[r])]
        if r:
            o = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                o += [_M14[a0] ^ _M11[a1] ^ _M13[a2] ^ _M9[a3], _M9[a0] ^ _M14[a1] ^ _M11[a2] ^ _M13[a3],
                      _M13[a0] ^ _M9[a1] ^ _M14[a2] ^ _M11[a3], _M11[a0] ^ _M13[a1] ^ _M9[a2] ^ _M14[a3]]
            s = o
    return bytes(s)


def _aes_enc_block(rk, blk: bytes) -> bytes:
    nr = len(rk) - 1
    s = [a ^ b for a, b in zip(blk, rk[0])]
    for r in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [s[((i // 4 + i % 4) % 4) * 4 + i % 4] for i in range(16)]
        if r != nr:
            o = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                o += [_M2[a0] ^ _M3[a1] ^ a2 ^ a3, a0 ^ _M2[a1] ^ _M3[a2] ^ a3,
                      a0 ^ a1 ^ _M2[a2] ^ _M3[a3], _M3[a0] ^ a1 ^ a2 ^ _M2[a3]]
            s = o
        s = [a ^ b for a, b in zip(s, rk[r])]
    return bytes(s)


def aes_cbc_decrypt(key: bytes, data: bytes, iv: Optional[bytes] = None, unpad: bool = True) -> bytes:
    if iv is None:
        iv, data = data[:16], data[16:]
    rk = _expand(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data) - len(data) % 16, 16):
        blk = data[i:i + 16]
        out += bytes(a ^ b for a, b in zip(_aes_dec_block(rk, blk), prev))
        prev = blk
    if unpad and out and 1 <= out[-1] <= 16:
        out = out[:-out[-1]]
    return bytes(out)


def aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    rk = _expand(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        prev = _aes_enc_block(rk, bytes(a ^ b for a, b in zip(data[i:i + 16], prev)))
        out += prev
    return bytes(out)


_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


# ---------------------------------------------------------------------------- fonts and text
_STD = {"space": " ", "exclam": "!", "quotedbl": '"', "numbersign": "#", "dollar": "$", "percent": "%",
        "ampersand": "&", "quotesingle": "'", "quoteright": "'", "quoteleft": "'", "parenleft": "(",
        "parenright": ")", "asterisk": "*", "plus": "+", "comma": ",", "hyphen": "-", "minus": "-",
        "endash": "-", "emdash": "-", "period": ".", "slash": "/", "colon": ":", "semicolon": ";",
        "less": "<", "equal": "=", "greater": ">", "question": "?", "at": "@", "bracketleft": "[",
        "backslash": "\\", "bracketright": "]", "asciicircum": "^", "underscore": "_", "grave": "`",
        "braceleft": "{", "bar": "|", "braceright": "}", "asciitilde": "~", "bullet": "*", "mu": "u",
        "plusminus": "+/-", "degree": "deg", "Omega": "Ohm", "multiply": "x", "overscore": "~",
        "quotedblleft": '"', "quotedblright": '"', "nbspace": " ", "sfthyphen": "-", "periodcentered": "."}
_DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
for _k, _n in enumerate(_DIGITS):
    _STD[_n] = str(_k)


def glyph_char(name: str) -> str:
    if name in _STD:
        return _STD[name]
    if len(name) == 1:
        return name
    m = re.fullmatch(r"uni([0-9A-Fa-f]{4})+", name)
    if m:
        return "".join(chr(int(name[k:k + 4], 16)) for k in range(3, len(name), 4))
    m = re.fullmatch(r"u([0-9A-Fa-f]{4,6})", name)
    if m:
        return chr(int(m.group(1), 16))
    base = name.split(".")[0].split("_")[0]
    if base != name:
        return glyph_char(base) if base else ""
    m = re.fullmatch(r"(?:g|glyph|cid|G)(\d+)", name)
    if m:
        return ""
    return ""


def _parse_cmap(data: bytes) -> Tuple[Dict[int, str], List[Tuple[int, int, int]]]:
    """bfchar / bfrange of a ToUnicode map, and its codespace ranges (low, high, bytes)."""
    mp: Dict[int, str] = {}
    spaces: List[Tuple[int, int, int]] = []

    def u(b: bytes) -> str:
        try:
            return b.decode("utf-16-be", "ignore")
        except Exception:     # noqa: BLE001
            return ""
    lx = Lexer(data)
    toks = []
    while True:
        t = lx.token()
        if t is None:
            break
        if t == "[":
            arr = []
            while True:
                k = lx.token()
                if k is None or k == "]":
                    break
                arr.append(k)
            toks.append(arr)
        else:
            toks.append(t)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "begincodespacerange":
            i += 1
            while i + 1 < len(toks) and toks[i] != "endcodespacerange":
                a, b = toks[i], toks[i + 1]
                if isinstance(a, bytes) and isinstance(b, bytes):
                    spaces.append((int.from_bytes(a, "big"), int.from_bytes(b, "big"), len(a)))
                i += 2
        elif t == "beginbfchar":
            i += 1
            while i + 1 < len(toks) and toks[i] != "endbfchar":
                a, b = toks[i], toks[i + 1]
                if isinstance(a, bytes):
                    mp[int.from_bytes(a, "big")] = u(b) if isinstance(b, bytes) else (glyph_char(b) if isinstance(b, Name) else "")
                i += 2
        elif t == "beginbfrange":
            i += 1
            while i + 2 < len(toks) and toks[i] != "endbfrange":
                a, b, c = toks[i], toks[i + 1], toks[i + 2]
                if isinstance(a, bytes) and isinstance(b, bytes):
                    lo, hi = int.from_bytes(a, "big"), int.from_bytes(b, "big")
                    if hi - lo <= 65535:
                        if isinstance(c, list):
                            for k, x in enumerate(c):
                                if isinstance(x, bytes):
                                    mp[lo + k] = u(x)
                        elif isinstance(c, bytes) and c:
                            base = int.from_bytes(c, "big")
                            n = len(c)
                            for k in range(hi - lo + 1):
                                try:
                                    mp[lo + k] = (base + k).to_bytes(n, "big").decode("utf-16-be", "ignore")
                                except (OverflowError, UnicodeDecodeError):
                                    pass
                i += 3
        else:
            i += 1
    return mp, spaces


_WIN = {0x80: "€", 0x82: ",", 0x84: '"', 0x85: "...", 0x91: "'", 0x92: "'", 0x93: '"', 0x94: '"', 0x95: "*",
        0x96: "-", 0x97: "-", 0x99: "TM", 0xB0: "deg", 0xB1: "+/-", 0xB5: "u", 0xD7: "x"}


class Font:
    def __init__(self, doc: "Pdf", fd: dict) -> None:
        r = doc.resolve
        self.sub = str(r(fd.get("Subtype", "")))
        self.two = False
        self.map: Dict[int, str] = {}
        self.spaces: List[Tuple[int, int, int]] = []
        self.widths: Dict[int, float] = {}
        self.dw = 500.0
        self.scale = 0.001
        self.enc: Dict[int, str] = {}
        tu = r(fd.get("ToUnicode"))
        if isinstance(tu, Stream):
            try:
                self.map, self.spaces = _parse_cmap(doc.stream_data(tu))
            except Exception:     # noqa: BLE001
                self.map = {}
        if self.sub == "Type0":
            self.two = True
            enc = r(fd.get("Encoding"))
            if isinstance(enc, Stream):
                _m, sp = _parse_cmap(doc.stream_data(enc))
                if sp and not self.spaces:
                    self.spaces = sp
            desc = r(fd.get("DescendantFonts"))
            if isinstance(desc, list) and desc:
                cf = r(desc[0])
                if isinstance(cf, dict):
                    self.dw = float(r(cf.get("DW", 1000)) or 1000)
                    w = r(cf.get("W"))
                    if isinstance(w, list):
                        w = [r(x) for x in w]
                        i = 0
                        while i < len(w):
                            a = w[i]
                            if i + 1 < len(w) and isinstance(w[i + 1], list):
                                for k, v in enumerate(r(w[i + 1])):
                                    v = r(v)
                                    if isinstance(v, (int, float)):
                                        self.widths[int(a) + k] = float(v)
                                i += 2
                            elif i + 2 < len(w):
                                for c in range(int(a), min(int(w[i + 1]), int(a) + 65535) + 1):
                                    self.widths[c] = float(w[i + 2])
                                i += 3
                            else:
                                break
        else:
            fc = r(fd.get("FirstChar", 0)) or 0
            ws = r(fd.get("Widths"))
            if isinstance(ws, list):
                for k, v in enumerate(ws):
                    v = r(v)
                    if isinstance(v, (int, float)):
                        self.widths[int(fc) + k] = float(v)
            if self.sub == "Type3":
                fm = r(fd.get("FontMatrix"))
                if isinstance(fm, list) and fm:
                    self.scale = float(r(fm[0]) or 0.001)
                    self.dw = 0.0
            else:
                fdesc = r(fd.get("FontDescriptor"))
                if isinstance(fdesc, dict):
                    mw = r(fdesc.get("MissingWidth"))
                    if isinstance(mw, (int, float)) and mw:
                        self.dw = float(mw)
            enc = r(fd.get("Encoding"))
            if isinstance(enc, dict):
                diffs = r(enc.get("Differences"))
                if isinstance(diffs, list):
                    code = 0
                    for x in diffs:
                        x = r(x)
                        if isinstance(x, int):
                            code = x
                        elif isinstance(x, Name):
                            self.enc[code] = glyph_char(str(x))
                            code += 1
            self.mac = isinstance(enc, Name) and enc == "MacRomanEncoding"

    def codes(self, s: bytes) -> List[int]:
        if not self.two:
            return list(s)
        if self.spaces and any(n == 1 for _a, _b, n in self.spaces):
            out = []
            i = 0
            while i < len(s):
                done = False
                for n in (1, 2, 3, 4):
                    if i + n > len(s):
                        break
                    v = int.from_bytes(s[i:i + n], "big")
                    if any(nn == n and lo <= v <= hi for lo, hi, nn in self.spaces):
                        out.append(v)
                        i += n
                        done = True
                        break
                if not done:
                    out.append(s[i])
                    i += 1
            return out
        return [int.from_bytes(s[i:i + 2], "big") for i in range(0, len(s) - 1, 2)]

    def char(self, c: int) -> str:
        if c in self.map:
            return self.map[c]
        if self.two:
            return ""
        if c in self.enc:
            return self.enc[c]
        if getattr(self, "mac", False) and c >= 128:
            return bytes([c]).decode("mac_roman", "ignore")
        if c in _WIN:
            return _WIN[c]
        return chr(c) if 32 <= c < 127 or 160 <= c < 256 else ""

    def width(self, c: int) -> float:
        return self.widths.get(c, self.dw) * self.scale


def _mat(a, b):
    """a x b for 6-number affine matrices [a b c d e f]."""
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


class Glyph:
    __slots__ = ("ch", "x", "y", "x1", "y1", "size", "dx", "dy")

    def __init__(self, ch, x, y, x1, y1, size, dx, dy):
        self.ch, self.x, self.y, self.x1, self.y1, self.size, self.dx, self.dy = ch, x, y, x1, y1, size, dx, dy


class Word:
    """One word on a page. x, y: left end of the baseline (PDF points, Y up); x1: right end; size: font height;
    upright: True for normal left-to-right text."""
    __slots__ = ("text", "x", "y", "x1", "size", "page", "upright")

    def __init__(self, text, x, y, x1, size, page, upright=True):
        self.text, self.x, self.y, self.x1, self.size, self.page, self.upright = text, x, y, x1, size, page, upright

    def __repr__(self) -> str:
        return "Word(%r p%d %.0f,%.0f s%.1f)" % (self.text, self.page, self.x, self.y, self.size)


# ---------------------------------------------------------------------------- the document
_OBJ = re.compile(rb"(\d{1,10})\s+(\d{1,5})\s+obj\b")


class Pdf:
    def __init__(self, data: bytes) -> None:
        if not data.lstrip()[:5].startswith(b"%PDF") and b"%PDF" not in data[:1024]:
            raise PdfError("This is not a PDF file.")
        self.data = data
        self.objs: Dict[int, object] = {}
        self.key: Optional[bytes] = None
        self.aes = False
        self.v5 = False
        self.fonts: Dict[int, Font] = {}
        self._ready = False
        self._index()
        self._security()

    # -- reading objects
    def _index(self) -> None:
        d = self.data
        later: List[Tuple[int, int, dict, int]] = []
        pos = 0
        while True:
            m = _OBJ.search(d, pos)
            if not m:
                break
            pos = m.end()
            if m.start() and d[m.start() - 1:m.start()] not in b" \t\r\n\x0c\x00>]":
                continue
            num, gen = int(m.group(1)), int(m.group(2))
            lx = Lexer(d, m.end())
            try:
                obj = parse_object(lx)
            except (RecursionError, ValueError, IndexError):
                continue
            save = lx.i
            t = lx.token()
            if isinstance(obj, dict) and t == "stream":
                p = lx.i
                if d[p:p + 2] == b"\r\n":
                    p += 2
                elif d[p:p + 1] in (b"\n", b"\r"):
                    p += 1
                later.append((num, gen, obj, p))
                self.objs[num] = Stream(obj, b"", num, gen)
                ln = obj.get("Length")
                if isinstance(ln, int) and 0 < ln <= len(d) - p and b"endstream" in d[p + ln:p + ln + 20]:
                    pos = p + ln
                else:
                    e = d.find(b"endstream", p)
                    pos = e if e > 0 else len(d)
            else:
                lx.i = save
                self.objs[num] = obj
                pos = max(pos, lx.i)
        for num, gen, od, p in later:
            ln = od.get("Length")
            if isinstance(ln, Ref):
                ln = self.objs.get(ln.num)
            raw = None
            if isinstance(ln, int) and 0 <= ln <= len(d) - p:
                end = d[p + ln:p + ln + 20]
                if b"endstream" in end:
                    raw = d[p:p + ln]
            if raw is None:
                e = d.find(b"endstream", p)
                if e < 0:
                    e = len(d)
                raw = d[p:e].rstrip(b"\r\n")
            st = self.objs.get(num)
            if isinstance(st, Stream):
                st.raw = raw
        # trailer(s): the last one wins (also from xref streams)
        self.trailer: dict = {}
        for m in re.finditer(rb"trailer\s*<<", d):
            try:
                t = parse_object(Lexer(d, m.end() - 2))
                if isinstance(t, dict):
                    self.trailer.update({k: v for k, v in t.items() if k not in self.trailer or k in ("Root", "Encrypt", "ID")})
            except (RecursionError, ValueError, IndexError):
                pass
        objstms = []
        for num, o in list(self.objs.items()):
            if isinstance(o, Stream):
                ty = o.dict.get("Type")
                if ty == "XRef":
                    for k in ("Root", "Encrypt", "ID", "Info"):
                        if k in o.dict and k not in self.trailer:
                            self.trailer[k] = o.dict[k]
                elif ty == "ObjStm":
                    objstms.append(o)
        self._objstms = objstms

    def _load_objstms(self) -> None:
        for o in self._objstms:
            try:
                data = self.stream_data(o)
                n = int(o.dict.get("N", 0))
                first = int(o.dict.get("First", 0))
                lx = Lexer(data)
                pairs = []
                for _ in range(n):
                    a, b = lx.token(), lx.token()
                    if not isinstance(a, int) or not isinstance(b, int):
                        break
                    pairs.append((a, b))
                for num, off in pairs:
                    if num in self.objs and not isinstance(self.objs[num], Stream):
                        continue
                    if num in self.objs:
                        continue
                    self.objs[num] = parse_object(Lexer(data, first + off))
            except (RecursionError, ValueError, IndexError, PdfError):
                continue
        self._objstms = []

    def resolve(self, o, depth: int = 0):
        while isinstance(o, Ref) and depth < 32:
            if o.num not in self.objs and self._objstms and self._ready:
                self._load_objstms()
            o = self.objs.get(o.num)
            depth += 1
        return o

    # -- security handler (empty user password only)
    def _security(self) -> None:
        enc = self.resolve(self.trailer.get("Encrypt"))
        self._ready = True
        if not isinstance(enc, dict):
            self._load_objstms()
            return
        self._enc_ref = self.trailer.get("Encrypt")
        if enc.get("Filter") != "Standard":
            raise PdfError("This PDF uses a security handler that is not supported (%s)." % enc.get("Filter"))
        v = int(enc.get("V", 0) or 0)
        rr = int(enc.get("R", 2) or 2)
        o = self._b(enc.get("O"))
        u = self._b(enc.get("U"))
        p = int(enc.get("P", 0) or 0)
        ids = self.resolve(self.trailer.get("ID"))
        id0 = self._b(ids[0]) if isinstance(ids, list) and ids else b""
        if v in (1, 2, 4) and rr <= 4:
            n = 5 if rr == 2 else int(enc.get("Length", 40) or 40) // 8
            if v == 4:
                cf = self.resolve(enc.get("CF")) or {}
                std = self.resolve(cf.get(str(enc.get("StmF", "StdCF")))) if isinstance(cf, dict) else None
                self.aes = isinstance(std, dict) and std.get("CFM") == "AESV2"
                n = 16
            h = hashlib.md5(_PAD + o[:32] + struct.pack("<i", p) + id0)
            if rr >= 4 and enc.get("EncryptMetadata") is False:
                h.update(b"\xff\xff\xff\xff")
            k = h.digest()
            if rr >= 3:
                for _ in range(50):
                    k = hashlib.md5(k[:n]).digest()
            self.key = k[:n]
            if rr == 2:
                good = _rc4(self.key, _PAD) == u[:32]
            else:
                x = hashlib.md5(_PAD + id0).digest()
                for i in range(20):
                    x = _rc4(bytes(b ^ i for b in self.key), x)
                good = x[:16] == u[:16]
            if not good:
                raise PdfError("This PDF needs a password to open. Open it in a PDF viewer and save or print it "
                               "as a new PDF without a password, then try again.")
        elif v == 5:
            ue = self._b(enc.get("UE"))
            vs, ks = u[32:40], u[40:48]
            if rr == 5:
                ok = hashlib.sha256(vs).digest() == u[:32]
                ik = hashlib.sha256(ks).digest()
            else:
                ok = self._h6(b"", vs) == u[:32]
                ik = self._h6(b"", ks)
            if not ok:
                raise PdfError("This PDF needs a password to open. Open it in a PDF viewer and save or print it "
                               "as a new PDF without a password, then try again.")
            self.key = aes_cbc_decrypt(ik, ue, iv=b"\0" * 16, unpad=False)
            self.aes = True
            self.v5 = True
        else:
            raise PdfError("This PDF's protection (V %d, R %d) is not supported." % (v, rr))
        self._load_objstms()

    def _h6(self, pw: bytes, salt: bytes, udata: bytes = b"") -> bytes:
        k = hashlib.sha256(pw + salt + udata).digest()
        i = 0
        while True:
            k1 = (pw + k + udata) * 64
            e = aes_cbc_encrypt(k[:16], k[16:32], k1)
            m = sum(e[:16]) % 3
            k = (hashlib.sha256, hashlib.sha384, hashlib.sha512)[m](e).digest()
            i += 1
            if i >= 64 and e[-1] <= i - 32:
                break
        return k[:32]

    def _b(self, o) -> bytes:
        o = self.resolve(o)
        return o if isinstance(o, bytes) else (str(o).encode("latin-1") if o is not None else b"")

    def decrypt(self, data: bytes, num: int, gen: int) -> bytes:
        if self.key is None or not data:
            return data
        if self.v5:
            k = self.key
        else:
            k = hashlib.md5(self.key + struct.pack("<I", num)[:3] + struct.pack("<I", gen)[:2]
                            + (b"sAlT" if self.aes else b"")).digest()[:min(16, len(self.key) + 5)]
        if self.aes:
            return aes_cbc_decrypt(k, data) if len(data) >= 32 else b""
        return _rc4(k, data)

    def text_string(self, o, num: int = 0, gen: int = 0) -> str:
        """A text string (Info title) decoded; strings inside objects are decrypted with their object's key."""
        o = self.resolve(o)
        if not isinstance(o, bytes):
            return str(o or "")
        if self.key is not None and num:
            o = self.decrypt(o, num, gen)
        if o[:2] == b"\xfe\xff":
            return o[2:].decode("utf-16-be", "ignore")
        return o.decode("latin-1", "ignore")

    def stream_data(self, st: Stream) -> bytes:
        if st._data is not None:
            return st._data
        data = st.raw
        if self.key is not None and st.dict.get("Type") != "XRef":
            data = self.decrypt(data, st.num, st.gen)
        flt = self.resolve(st.dict.get("Filter"))
        parms = self.resolve(st.dict.get("DecodeParms"))
        flts = flt if isinstance(flt, list) else ([flt] if flt else [])
        pl = parms if isinstance(parms, list) else [parms] * len(flts)
        for f, pm in zip([self.resolve(x) for x in flts], [self.resolve(x) for x in pl] + [None] * len(flts)):
            if f in ("FlateDecode", "Fl"):
                data = _flate(data)
            elif f in ("ASCIIHexDecode", "AHx"):
                h = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
                data = bytes.fromhex((h + b"0" * (len(h) % 2)).decode())
            elif f in ("ASCII85Decode", "A85"):
                data = _a85(data)
            elif f in ("LZWDecode", "LZW"):
                ec = int(pm.get("EarlyChange", 1)) if isinstance(pm, dict) else 1
                data = _lzw(data, ec)
            elif f in ("RunLengthDecode", "RL"):
                data = _rle(data)
            elif f == "Crypt":
                continue
            else:                       # a picture (DCT, JPX, CCITT, JBIG2): no text in it
                data = b""
                break
            if isinstance(pm, dict) and int(pm.get("Predictor", 1) or 1) >= 10:
                data = _png_predict(data, int(pm.get("Columns", 1) or 1), int(pm.get("Colors", 1) or 1),
                                    int(pm.get("BitsPerComponent", 8) or 8))
        st._data = data
        return data

    # -- pages
    def pages(self) -> List[dict]:
        root = self.resolve(self.trailer.get("Root"))
        out: List[dict] = []
        if isinstance(root, dict):
            self._walk(self.resolve(root.get("Pages")), {}, out, set())
        if not out:                       # no usable page tree: every /Type /Page object in file order
            for num in sorted(self.objs):
                o = self.objs[num]
                if isinstance(o, dict) and o.get("Type") == "Page":
                    out.append(dict(o))
        return out

    def _walk(self, node, inh: dict, out: List[dict], seen: set) -> None:
        if not isinstance(node, dict) or id(node) in seen or len(out) > 5000:
            return
        seen.add(id(node))
        inh = dict(inh)
        for k in ("Resources", "MediaBox", "Rotate"):
            if k in node:
                inh[k] = node[k]
        kids = self.resolve(node.get("Kids"))
        if node.get("Type") == "Page" or not isinstance(kids, list):
            pg = dict(inh)
            pg.update(node)
            out.append(pg)
            return
        for k in kids:
            self._walk(self.resolve(k), inh, out, seen)

    def _font(self, ref) -> Optional[Font]:
        key = ref.num if isinstance(ref, Ref) else id(ref)
        if key not in self.fonts:
            fd = self.resolve(ref)
            try:
                self.fonts[key] = Font(self, fd) if isinstance(fd, dict) else None   # type: ignore[assignment]
            except (RecursionError, ValueError, TypeError, IndexError, PdfError):
                self.fonts[key] = None   # type: ignore[assignment]
        return self.fonts[key]

    def page_words(self, page: dict, pno: int, budget: int = 3_000_000) -> List[Word]:
        """The words of one page. ``budget``: give up on a page after this many content operators."""
        glyphs: List[Glyph] = []
        res = self.resolve(page.get("Resources")) or {}
        cont = self.resolve(page.get("Contents"))
        parts = cont if isinstance(cont, list) else [cont]
        data = b"\n".join(self.stream_data(s) for s in (self.resolve(p) for p in parts) if isinstance(s, Stream))
        state = {"ops": 0, "budget": budget}
        self._run(data, res if isinstance(res, dict) else {}, [1, 0, 0, 1, 0, 0], glyphs, state, 0)
        return _words(glyphs, pno)

    def _run(self, data: bytes, res: dict, ctm, glyphs: List[Glyph], state: dict, depth: int) -> None:
        r = self.resolve
        fonts = r(res.get("Font")) or {}
        xobjs = r(res.get("XObject")) or {}
        lx = Lexer(data)
        stack: list = []
        gs: list = []
        tm = [1, 0, 0, 1, 0, 0]
        tlm = [1, 0, 0, 1, 0, 0]
        tc = tw = rise = 0.0
        th = 1.0
        tl = 0.0
        font: Optional[Font] = None
        fs = 1.0

        def show(s: bytes) -> None:
            nonlocal tm
            if font is None:
                return
            for c in font.codes(s):
                w0 = font.width(c)
                m = _mat(tm, ctm)
                trm = _mat([fs * th, 0, 0, fs, 0, rise], m)
                size = math.hypot(trm[2], trm[3])
                tx = (w0 * fs + tc + (tw if (c == 32 and not font.two) else 0.0)) * th
                glyphs.append(Glyph(font.char(c), trm[4], trm[5], trm[4] + tx * m[0], trm[5] + tx * m[1],
                                    size, m[0], m[1]))
                tm = [tm[0], tm[1], tm[2], tm[3], tm[4] + tx * tm[0], tm[5] + tx * tm[1]]
        while True:
            t = lx.token()
            if t is None:
                break
            if not isinstance(t, Op):
                if t == "[":
                    stack.append(parse_object(lx, t))
                elif t == "<<":
                    stack.append(parse_object(lx, t))
                else:
                    stack.append(t)
                continue
            state["ops"] += 1
            if state["ops"] > state["budget"]:
                return
            try:
                if t == "BI":               # inline image: skip to EI
                    e = re.search(rb"\sEI(?=[\s/]|$)", data[lx.i:])
                    lx.i = lx.i + (e.end() if e else len(data))
                elif t == "q":
                    gs.append(list(ctm))
                elif t == "Q":
                    if gs:
                        ctm = gs.pop()
                elif t == "cm" and len(stack) >= 6:
                    ctm = _mat([float(v) for v in stack[-6:]], ctm)
                elif t == "BT":
                    tm = [1, 0, 0, 1, 0, 0]
                    tlm = [1, 0, 0, 1, 0, 0]
                elif t == "Tf" and len(stack) >= 2:
                    fs = float(stack[-1])
                    fr = fonts.get(str(stack[-2])) if isinstance(fonts, dict) else None
                    font = self._font(fr) if fr is not None else None
                elif t == "Tc" and stack:
                    tc = float(stack[-1])
                elif t == "Tw" and stack:
                    tw = float(stack[-1])
                elif t == "Tz" and stack:
                    th = float(stack[-1]) / 100.0
                elif t == "TL" and stack:
                    tl = float(stack[-1])
                elif t == "Ts" and stack:
                    rise = float(stack[-1])
                elif t in ("Td", "TD") and len(stack) >= 2:
                    tx, ty = float(stack[-2]), float(stack[-1])
                    if t == "TD":
                        tl = -ty
                    tlm = _mat([1, 0, 0, 1, tx, ty], tlm)
                    tm = list(tlm)
                elif t == "Tm" and len(stack) >= 6:
                    tlm = [float(v) for v in stack[-6:]]
                    tm = list(tlm)
                elif t == "T*":
                    tlm = _mat([1, 0, 0, 1, 0, -tl], tlm)
                    tm = list(tlm)
                elif t == "Tj" and stack and isinstance(stack[-1], bytes):
                    show(stack[-1])
                elif t in ("'", '"') and stack:
                    if t == '"' and len(stack) >= 3:
                        tw, tc = float(stack[-3]), float(stack[-2])
                    tlm = _mat([1, 0, 0, 1, 0, -tl], tlm)
                    tm = list(tlm)
                    if isinstance(stack[-1], bytes):
                        show(stack[-1])
                elif t == "TJ" and stack and isinstance(stack[-1], list):
                    for x in stack[-1]:
                        if isinstance(x, bytes):
                            show(x)
                        elif isinstance(x, (int, float)):
                            adj = -float(x) / 1000.0 * fs * th
                            tm = [tm[0], tm[1], tm[2], tm[3], tm[4] + adj * tm[0], tm[5] + adj * tm[1]]
                            if float(x) < -180 and glyphs:
                                glyphs.append(Glyph(" ", 0, 0, 0, 0, 0, 0, 0))
                elif t == "Do" and stack and depth < 8 and isinstance(xobjs, dict):
                    xo = r(xobjs.get(str(stack[-1])))
                    if isinstance(xo, Stream) and xo.dict.get("Subtype") == "Form":
                        m = r(xo.dict.get("Matrix"))
                        fm = [float(r(v)) for v in m] if isinstance(m, list) and len(m) == 6 else [1, 0, 0, 1, 0, 0]
                        xres = r(xo.dict.get("Resources"))
                        self._run(self.stream_data(xo), xres if isinstance(xres, dict) else res, _mat(fm, ctm),
                                  glyphs, state, depth + 1)
            except (TypeError, ValueError, ZeroDivisionError, OverflowError):
                pass
            stack = []


def _words(glyphs: List[Glyph], pno: int) -> List[Word]:
    """Join glyphs into words: a new word at a space, a gap of more than 0.25 em, or a jump."""
    out: List[Word] = []
    cur: List[Glyph] = []

    def flush() -> None:
        if not cur:
            return
        txt = "".join(g.ch for g in cur).strip()
        if txt:
            g0, g1 = cur[0], cur[-1]
            up = abs(g0.dy) < 0.2 * max(abs(g0.dx), 1e-9) and g0.dx > 0
            out.append(Word(txt, g0.x, g0.y, g1.x1, g0.size, pno, up))
        cur.clear()
    for g in glyphs:
        if g.size == 0 or not g.ch.strip():
            flush()
            continue
        if cur:
            p = cur[-1]
            n = math.hypot(p.dx, p.dy) or 1.0
            ux, uy = p.dx / n, p.dy / n
            ex, ey = g.x - p.x1, g.y - p.y1
            gap = ex * ux + ey * uy
            perp = abs(-ex * uy + ey * ux)
            if perp > 0.35 * p.size or gap > 0.25 * p.size or gap < -0.6 * p.size or abs(g.size - p.size) > 0.3 * p.size:
                flush()
        cur.append(g)
        if " " in g.ch:
            flush()
    flush()
    return out


def read_words(data: bytes, max_pages: int = 60, progress: Optional[Callable[[int, int], None]] = None) -> Tuple[List[Word], int, str]:
    """All words of the first ``max_pages`` pages, the page count and the document title (may be empty)."""
    pdf = Pdf(data)
    pages = pdf.pages()
    title = ""
    info = pdf.trailer.get("Info")
    info_d = pdf.resolve(info)
    if isinstance(info_d, dict):
        tnum = info.num if isinstance(info, Ref) else 0
        tgen = info.gen if isinstance(info, Ref) else 0
        try:
            title = pdf.text_string(info_d.get("Title"), tnum, tgen).strip()
        except Exception:      # noqa: BLE001
            title = ""
    words: List[Word] = []
    n = min(len(pages), max_pages)
    for i in range(n):
        if progress:
            progress(i + 1, n)
        try:
            words += pdf.page_words(pages[i], i + 1)
        except (RecursionError, PdfError, MemoryError):
            continue
    return words, len(pages), title
