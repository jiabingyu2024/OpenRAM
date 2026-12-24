"""AMI06 devices and GDS records, adapted from the TinyMIPS TM4 generator."""

import math, struct
from pathlib import Path
from collections import defaultdict

P = Path


def rec(k, d=0, b=b""):
    if len(b) % 2:
        b += b"\0"
    return struct.pack(">HBB", len(b) + 4, k, d) + b


def real(x):
    n = 64
    while x < 1 / 16:
        x *= 16
        n -= 1
    return bytes([n]) + int(x * 2**56).to_bytes(7, "big")


def xy(*coords):
    return rec(16, 3, struct.pack(">" + "i" * len(coords), *[round(a * 1000) for a in coords]))


date = struct.pack(">12h", *([2026, 12, 23, 0, 0, 0] * 2))


def ref(name, x, y, mx=False):
    return (
        rec(10)
        + rec(18, 6, name.encode())
        + (rec(26, 1, b"\x80\0") if mx else b"")
        + xy(x, y)
        + rec(17)
    )


def box(layer, x, y, u, v):
    assert u > x and v > y, (layer, x, y, u, v)
    return (
        rec(8)
        + rec(13, 2, struct.pack(">H", layer))
        + rec(14, 2, b"\0\0")
        + xy(x, y, u, y, u, v, x, v, x, y)
        + rec(17)
    )


def gds(file, cells):
    b = (
        rec(0, 2, b"\0\x03")
        + rec(1, 2, date)
        + rec(2, 6, b"TM")
        + rec(3, 5, real(0.001) + real(1e-9))
    )
    for name, body in cells.items():
        b += rec(5, 2, date) + rec(6, 6, name.encode()) + body + rec(7)
    P(file).write_bytes(b + rec(4))


H = 36.6
M = {1: 49, 2: 51, 3: 62}


class Cell:
    def __init__(self):
        self.body = b""
        self.w = 0
        self.ports = defaultdict(list)
        self.shapes = []
        self.sp = []

    def rect(self, l, x, y, u, v, net=None):
        self.body += box(l, x, y, u, v)
        if l in M.values():
            self.shapes.append((net, l, x, y, u, v))

    def square(self, l, x, y, r, net=None):
        self.rect(l, x - r, y - r, x + r, y + r, net)

    def cc(self, x, y, n):
        self.square(25, x, y, 0.3)
        self.square(49, x, y, 0.6, n)

    def gate(self, typ, A, Y, B=None):
        x = self.w
        tg = typ == "TG"
        nor = typ == "NOR"
        w = 12 if tg else 14.4 if B else 9.6
        self.w += w
        a = x + 2.4
        b = x + w - 3.6 if not tg else x + 9.6
        self.rect(42, x, 23.1, x + w, H)
        for cy, active, sel, n in [(2.1, 43, 44, "gnd"), (33.9, 43, 45, "vdd")]:
            self.square(active, a, cy, 0.6)
            self.square(sel, a, cy, 1.2)
            self.cc(a, cy, n)
            self.rect(
                49,
                a - 0.6,
                min(cy, 0 if n == "gnd" else H),
                a + 0.6,
                max(cy, 0 if n == "gnd" else H),
                n,
            )
        for p in [False, True]:
            y = 25.2 if p else 4.5
            high = y + (3 if p else 1.5)
            cy = (y + high) / 2
            v = "vdd" if p else "gnd"
            self.rect(43, a - 0.6, y, b + 0.6, high)
            self.rect(44 if p else 45, a - 1.2, y - 0.6, b + 1.2, high + 0.6)
            parallel = B and not tg and (p != nor)
            src = A if tg else v
            end = v if parallel else Y
            self.cc(a, cy, src)
            self.cc(b, cy, end)
            if not tg:
                for i in [a, b] if parallel else [a]:
                    self.rect(49, i - 0.6, cy if p else 0, i + 0.6, H if p else cy, v)
            mid = x + 6.6
            if parallel:
                self.cc(mid, cy, Y)

            def mos(d, g, s):
                self.sp.append(
                    "M%d %s %s %s %s ami06%s W=%su L=0.6u"
                    % (len(self.sp), d, g, s, v, "P" if p else "N", 3 if p else 1.5)
                )

            if tg:
                mos(Y, B[p], A)
            elif B:
                inner = Y if parallel else "int" + str(len(self.sp))
                mos(inner, A, v)
                mos(inner if parallel else Y, B, v if parallel else inner)
            else:
                mos(Y, A, v)
        if tg:
            self.rect(49, a - 0.6, 4.65, a + 0.6, 27.3, A)
            self.ports[A].append((a, 16.5))
            polys = [(x + 4.8, 10.5, 3.6, 11.1, B[0]), (x + 7.2, 20.4, 19.8, 29.1, B[1])]
        else:
            polys = [(x + 3.6, 10.5, 3.6, 29.1, A)]
            if B:
                polys.append((x + 8.4, 12.9, 3.6, 29.1, B))
        for px, py, lo, hi, n in polys:
            self.rect(46, px - 0.3, lo, px + 0.3, hi)
            self.square(46, px, py, 0.6)
            self.cc(px, py, n)
            self.ports[n].append((px, py))
        if B and not tg:
            cy = 8.4 if nor else 22.2
            self.rect(
                49,
                mid - 0.6,
                min(cy, 5.25 if nor else 26.7),
                mid + 0.6,
                max(cy, 5.25 if nor else 26.7),
                Y,
            )
            self.rect(49, mid - 0.6, cy - 0.6, b + 0.6, cy + 0.6, Y)
            self.rect(49, b - 0.6, cy if nor else 4.65, b + 0.6, 27.3 if nor else cy, Y)
        else:
            self.rect(49, b - 0.6, 4.65, b + 0.6, 27.3, Y)
        self.ports[Y].append((b, 16.5))

    def wire(self, n, track=None, bus=False):
        X = []
        for x, y in self.ports[n]:
            X.append(x)
            self.square(50, x, y, 0.3)
            self.square(49, x, y, 0.6, n)
            t = y if track is None else track
            self.rect(51, x - 0.6, min(y, t) - 0.6, x + 0.6, max(y, t) + 0.6, n)
            if track is not None:
                self.square(61, x, t, 0.3)
                self.square(62, x, t, 0.9, n)
        if track is not None:
            self.rect(
                62, 0 if bus else min(X) - 0.9, t - 0.9, self.w if bus else max(X) + 0.9, t + 0.9, n
            )

    def finish(self):
        self.rect(49, 0, 0, self.w, 1.2, "gnd")
        self.rect(49, 0, H - 1.2, self.w, H, "vdd")
