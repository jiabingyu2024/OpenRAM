"""Single-port OpenRAM implementation for three routing layers, no M4.
Registered inputs on rising edge. High phase precharges both bitlines;
low phase selects exactly one wordline. Cross-coupled NAND read latch.
"""

import copy
import json
from openram import OPTS
from openram.modules.pattern import pattern
from openram.sram_factory import factory
from .geometry import Cell, H, box, ref, gds, math, Path, defaultdict


def bitcell():
    c = Cell()
    c.w = 24
    c.rect(42, 0, 23.1, c.w, H)
    for x in (7.2, 16.8):
        for y, l, n, a in [(2.1, 44, "gnd", 0.6), (33.9, 45, "vdd", H - 0.6)]:
            c.square(43, x, y, 0.6)
            c.square(l, x, y, 1.2)
            c.cc(x, y, n)
            c.rect(49, x - 0.6, min(y, a) - 0.6, x + 0.6, max(y, a) + 0.6, n)
        c.rect(49, x - 0.6, 4.65, x + 0.6, 26.55)
    # Narrow access devices, double-width pull-downs, minimum PMOS.
    for y, sel in [(4.5, 45), (25.2, 44)]:
        a, b = (1.8, 22.2) if sel == 45 else (6.6, 17.4)
        c.rect(43, a, y, b, y + 1.5)
        c.rect(sel, a - 0.6, y - 0.6, b + 0.6, y + 2.1)
        if sel == 45:
            c.rect(43, 6.6, y, 17.4, y + 3)
            c.rect(sel, 6, y, 18, y + 3.6)
        for x in ([2.4, 21.6] if sel == 45 else []) + [7.2, 12, 16.8]:
            c.cc(x, y + 0.75, None)
    c.rect(49, 11.4, 0, 12.6, 5.85)
    c.rect(49, 11.4, 25.35, 12.6, H)
    for x, n in [(4.8, "wl"), (19.2, "wl"), (9.6, "sn"), (14.4, "s")]:
        y = 10.5 if n == "wl" else 13.5
        c.rect(46, x - 0.3, 3.6, x + 0.3, 10.5 if n == "wl" else 27.6)
        c.square(46, x, y, 0.6)
        c.cc(x, y, n)
        c.ports[n].append((x, y))
    c.ports["s"].append((7.2, 16.5))
    c.ports["sn"].append((16.8, 16.5))
    for name, y in [("wl", 10.5), ("s", 16.5), ("sn", 19.8)]:
        c.wire(name, y, name == "wl")
    for x in (2.4, 21.6):
        c.square(50, x, 5.25, 0.3)
        c.rect(51, x - 0.6, 0, x + 0.6, H)
    c.finish()
    c.sp = [
        "M0 s wl bl gnd ami06N W=1.5u L=0.6u",
        "M1 sn wl br gnd ami06N W=1.5u L=0.6u",
        "M2 s sn gnd gnd ami06N W=3u L=0.6u",
        "M3 sn s gnd gnd ami06N W=3u L=0.6u",
        "M4 s sn vdd vdd ami06P W=1.5u L=0.6u",
        "M5 sn s vdd vdd ami06P W=1.5u L=0.6u",
    ]
    return c


class Tile:
    is_bitcell = True
    rotate = 0

    def __init__(self, cell, mx):
        self.width, self.height = cell.width, cell.height
        self.mirror = "MX" if mx else ""

    def place(self, offset, mirror, rotate):
        self.x, self.y = offset

    def rx(self):
        return self.x + self.width

    def uy(self):
        return self.y + (0 if self.mirror else self.height)


class Bank:
    def __init__(self, name, config):
        config.set_local_config(self)
        if (
            OPTS.process_corners != ["TT"]
            or OPTS.supply_voltages != [5]
            or OPTS.temperatures != [27]
            or OPTS.use_pex
            or OPTS.num_spare_rows
        ):
            raise ValueError("This port characterizes TT at 5 V and 27 C, no spares or PEX")
        self.mux8 = self.words_per_row == 8
        if self.mux8 and (self.num_words, self.word_size, self.num_rows, self.num_cols) != (256, 8, 32, 64):
            raise ValueError("8:1 mux requires a single 256x8 array")
        if (
            self.num_banks != 1
            or self.words_per_row not in (1, 8)
            or self.num_rows not in (16, 32, 64, 128, 256)
            or self.word_size not in (2, 4, 8)
            or self.write_size != self.word_size
            or self.num_spare_cols
            or OPTS.num_rw_ports != 1
            or OPTS.num_w_ports
            or OPTS.num_r_ports
            or OPTS.netlist_only
        ):
            raise ValueError(
                "Requires 16..256 rows (power of 2), 2/4/8 columns, single 1RW, full word"
            )
        self.name = name
        self.addr = ["addr0_" + str(i) for i in range(self.addr_size)]
        self.din = ["din0_" + str(i) for i in range(self.word_size)]
        self.dout = ["dout0_" + str(i) for i in range(self.word_size)]
        self.inputs = ["clk0", "csb0", "web0"] + self.addr + self.din
        self.pins = self.inputs + self.dout
        self.coords = {}
        self.lines = []
        self.cells = {}
        self.body = bytearray()
        self.trunks = defaultdict(list)
        self.strap = {"gnd": 3, "vdd": 7.8}
        self.insts = []
        self.cell_inst = {}

    def add_existing_inst(self, inst, name):
        obj = copy.copy(inst)
        obj.name = name
        self.insts.append(obj)
        return obj

    def connect_inst(self, pins):
        self.insts[-1].pins = pins

    def get_bitcell_pins(self, row, col):
        wordline = "lw%d_%d" % (row, col//8) if self.mux8 else "wl%d" % row
        return ["bl%d" % col, "br%d" % col, wordline, "vdd", "gnd"]

    def devices(self, c, pre="", local=()):
        for line in c.sp:
            _, d, g, s, b, m, w, l = line.split()
            nets = [pre + n if n in local or n.startswith("int") else n for n in (d, g, s, b)]
            self.lines.append("M%d %s %s %s %s" % (len(self.lines), " ".join(nets), m, w, l))

    def create_netlist(self):
        cell = factory.create(module_type=OPTS.bitcell)
        self.pattern = pattern(
            self,
            "core",
            [[Tile(cell, False)], [Tile(cell, True)]],
            self.num_rows,
            self.num_cols,
            "bit_r{}_c{}",
        )
        self.pattern.connect_array()
        self.bit = bitcell()
        self.dec = []
        for row in range(self.num_rows):
            for col in range(self.num_cols):
                inst = self.cell_inst[row, col]
                self.lines.append("X%s %s A6_BIT" % (inst.name, " ".join(inst.pins)))
            self.dec.append(self.decoder(row))
            if self.mux8:
                for way in range(8):
                    driver = Cell()
                    suffix = "%d_%d" % (row,way)
                    driver.gate("NAND", "wl%d" % row, "ln"+suffix, "ys%d" % way)
                    driver.gate("INV", "ln"+suffix, "lw"+suffix)
                    self.devices(driver, "seg"+suffix+"_")
        self.periph = []

        def newrow():
            c = Cell()
            self.periph.append(c)
            return c.gate

        def dff(g, d, q):
            # positive-edge transmission-gate master and slave
            for i, a, b in [(q + "m", d, q + "mid"), (q + "s", q + "mid", q)]:
                clk = ("clk0", "clkb") if q == "csn" else ("gclk", "gclkb")
                en = clk[::-1] if i.endswith("m") else clk
                g("TG", a, i, en)
                g("INV", i, b)
                g("INV", b, i + "f")
                g("TG", i + "f", i, en[::-1])

        for j in range(self.word_size):
            if j % (8 if self.mux8 else 2) == 0:
                g = newrow()
            k = str(j)
            # Two switched precharge paths, complementary write gates,
            # full-swing differential sensing into an SR latch.
            bl_l, bl_r = (("ml" + k, "mr" + k) if self.mux8 else ("bl" + k, "br" + k))
            for bl, data in [(bl_l, "dp" + k), (bl_r, "dn" + k)]:
                g("TG", "vdd", bl, ("pre", "preb"))
                for _ in range(2):
                    g("TG", data, bl, ("write", "writeb"))
            for _ in range(2):
                g("INV", "d" + k, "dn" + k)
                g("INV", "dn" + k, "dp" + k)
            g("NAND", bl_l, "qn" + k, "q" + k)
            g("NAND", bl_r, "q" + k, "qn" + k)
            g("INV", "qn" + k, self.dout[j])
        for j, d in enumerate(self.din + self.addr + ["csb0", "web0"]):
            if j % (16 if self.mux8 else 4) == 0:
                g = newrow()
            q = (
                "d" + d[5:]
                if d in self.din
                else "a" + d[6:] if d in self.addr else "csn" if d == "csb0" else "wen"
            )
            dff(g, d, q)
        if not self.mux8:
            g = newrow()
        # Disable write directly from clock, before FF outputs update.
        # Low-transparent latch holds the selected clock enable through high phase.
        g("INV", "clk0", "clkb")
        g("TG", "csb0", "selb", ("clkb", "clk0"))
        g("INV", "selb", "sel")
        g("INV", "sel", "selfb")
        g("TG", "selfb", "selb", ("clk0", "clkb"))
        for _ in range(4):
            g("NAND", "clk0", "gclkb", "sel")
            g("INV", "gclkb", "gclk")
        if not self.mux8:
            g = newrow()
        g("NOR", "csn", "canwrite", "wen")
        g("INV", "canwrite", "nowrite")
        for _ in range(4):
            g("NOR", "clk0", "write", "nowrite")
            g("INV", "write", "writeb")
        # Keep the bitlines charged between requests.
        for _ in range(3):
            g("NOR", "clk0", "preb", "csn")
            g("INV", "preb", "pre")
        g = newrow()
        for _ in range(max(2, self.num_rows // 16)):
            g("NOR", "clk0", "en", "csn")
        for j in range(self.addr_size):
            g("INV", "a%d" % j, "an%d" % j)
        if self.mux8:
            self.make_select(g)
        for i, c in enumerate(self.periph):
            self.devices(c, "p%d_" % i)

    def make_select(self, g):
        # Column 8*way + bit. Select only during the active half-cycle.
        for way in range(8):
            def rail(i):
                return ("a" if (way >> i) & 1 else "an") + str(i)
            pair, third = "pair%d" % way, "third%d" % way
            s, sb = "ys%d" % way, "ysb%d" % way
            g("NAND", rail(0), pair, rail(1))
            g("NAND", rail(2), third, "en")
            for _ in range(6):
                g("NOR", pair, s, third)
                g("INV", s, sb)
        # Pitch-matched rows of precharge and bidirectional differential switches.
        self.switches = []
        for phase in ("charge", "mux"):
            c = Cell()
            for col in range(64):
                way, bit = divmod(col, 8)
                if bit == 0:
                    c.w += 24  # reserve one local wordline driver pitch
                control = ("ys%d" % way, "ysb%d" % way)
                pre = phase == "charge"
                c.gate("TG", "bl%d" % col, "vdd" if pre else "ml%d" % bit,
                       control[::-1] if pre else control)
                c.gate("TG", "vdd" if pre else "mr%d" % bit, "br%d" % col,
                       control[::-1] if pre else control)
            self.devices(c, phase)
            self.switches.append(c)

    def decoder(self, row):
        c = Cell()
        c.bus = {}
        last = None
        for i in range(self.row_addr_size + 1):
            bit = i + self.col_addr_size
            name = "r%d_%d" % (row, i)
            if i == self.row_addr_size:
                net = "en"
                c.bus[net] = c.w + 2.4
                y = "wl%d" % row
            else:
                net = ("a" if (row >> i) & 1 else "an") + str(bit)
                c.bus["a%d" % bit] = c.w + 2.4
                c.bus["an%d" % bit] = c.w + 4.8
                y = name
            c.w += 7.2
            # Alternate complemented partial products, exploiting both address rails.
            if i < self.row_addr_size and i % 2:
                comp = ("an" if (row >> i) & 1 else "a") + str(bit)
                c.gate("NOR", last, y, comp)
                last = y
            else:
                if i == self.row_addr_size and i % 2:
                    c.gate("INV", last, name + "p")
                    last = name + "p"
                c.gate("NAND", last or net, name + "n", net)
                last = name + "n"
                if i == self.row_addr_size:
                    for _ in range(4 if self.mux8 else 1):
                        c.gate("INV", last, y)
        self.devices(c, "r%d_" % row)
        return c

    def rect(self, l, x, y, u, v):
        self.body.extend(box(l, x, y, u, v))

    def tap(self, x, y):
        self.rect(61, x - 0.3, y - 0.3, x + 0.3, y + 0.3)
        self.rect(51, x - 0.6, y - 0.6, x + 0.6, y + 0.6)

    def strap_row(self, y, top=False):
        yy = y + (H - 0.6 if top else 0.6)
        self.rect(49, 1.8, yy - 0.6, self.W - 1.8, yy + 0.6)
        x = self.strap["vdd" if top else "gnd"]
        self.rect(50, x - 0.3, yy - 0.3, x + 0.3, yy + 0.3)

    def channel(self, pads, y):
        # Reuse tracks when horizontal spans are disjoint.
        tracks = []
        drops = []
        for n, points in sorted(pads.items(), key=lambda p: min(x for x, t in p[1])):
            cols = [x for x, t in points]
            if n in self.bus:
                cols.append(self.bus[n])
            left, right = min(cols), max(cols)
            i = next((i for i, end in enumerate(tracks) if end + 3 <= left), len(tracks))
            if i == len(tracks):
                tracks.append(right)
            else:
                tracks[i] = right
            t = y + 3 * i
            self.rect(62, left - 0.9, t - 0.9, right + 0.9, t + 0.9)
            if n in self.bus:
                self.trunks[n].append(t)
                self.tap(self.bus[n], t)
            for x, a in points:
                self.tap(x, t)
                if a is None:
                    drops.append((n, x, t))
                else:
                    self.rect(51, x - 0.6, min(t, a) - 0.6, x + 0.6, max(t, a) + 0.6)
        return y + 3 * len(tracks) + 3, drops

    def route_switches(self, xb, h, y):
        # M2 bitline spines run through the precharger to the selector.
        # No global track is allocated for any of the 128 local lines.
        for idx, c in enumerate(self.switches):
            pads = defaultdict(list)
            for name, points in c.ports.items():
                for x, t in points:
                    if name == "vdd":
                        c.rect(49, x - 0.6, t, x + 0.6, H)
                        continue
                    c.square(50, x, t, 0.3)
                    if name.startswith(("bl", "br")):
                        assert abs(x - (24 * (int(name[2:]) + int(name[2:])//8 + 1) + (2.4 if name[1] == "l" else 21.6))) < 1e-5
                        if idx:
                            self.rect(51, xb+x-0.6, h, xb+x+0.6, y+t+0.6)
                    else:
                        pads[name].append((xb+x, y+t))
            if idx == 0:
                for way in range(8):
                    pads["ys%d" % way].append((xb + 216*way + 8.4, 0.6))
            self.strap_row(y)
            self.strap_row(y, True)
            key = ("A6_PRE64", "A6_MUX8")[idx]
            self.cells[key] = c.body
            self.body.extend(ref(key, xb, y))
            y, _ = self.channel(pads, y + H + 3.6)
        return y

    def local_wordlines(self, xb):
        # Every ninth 24 um slot is a NAND/inverter pair. Its M2 select
        # traverses all 32 rows. M3 global decode passes below the local WL.
        c = Cell()
        c.gate("NAND", "row", "inv", "sel")
        c.gate("INV", "inv", "local")
        assert c.w == 24
        c.wire("row", 5.1, True)
        c.wire("sel")
        c.wire("inv", 22.5)
        c.wire("local", 10.5)
        c.rect(62, 20.4, 9.6, 24, 11.4)
        self.cells["A6_LOCAL_WL"] = c.body
        for r in range(32):
            y = H*(r + r%2)
            for way in range(8):
                self.body.extend(ref("A6_LOCAL_WL", xb + 216*way, y, bool(r%2)))
            t = y + (-5.1 if r%2 else 5.1)
            u = y + (-10.5 if r%2 else 10.5)
            self.rect(62, xb-0.9, min(t,u)-0.9, xb+0.9, max(t,u)+0.9)
            self.rect(62, xb, t-0.9, xb+216*7+24, t+0.9)

    def create_layout(self):
        self.pattern.place_array()
        self.cells["A6_BIT"] = self.bit.body
        # Vertical M2 tracks are reserved for nets crossing a row boundary.
        uses = defaultdict(int)
        for c in self.periph:
            for n in c.ports:
                uses[n] += 1
        extern = (
            set(self.pins)
            | set(self.dec[0].bus)
            | set("b%s%d" % (a, j) for a in "lr" for j in range(self.word_size))
        )
        if self.mux8:
            extern = set(self.pins) | set(self.dec[0].bus)
            for c in self.switches:
                extern.update(n for n in c.ports if not n.startswith(("bl", "br")))
        crossing = sorted((extern | {n for n, v in uses.items() if v > 1}) - {"vdd", "gnd"})
        self.bus = {n: 12 + i * 2.4 for i, n in enumerate(crossing)}
        x0 = 12 + len(crossing) * 2.4
        xb = x0 + self.dec[0].w
        if self.mux8:
            self.width += 8 * 24
            self.local_wordlines(xb)
        self.W = (
            math.ceil((max(x0 + max(c.w for c in self.periph), xb + self.width) + 6) / 2.4) * 2.4
        )
        for inst in self.insts:
            self.body.extend(ref("A6_BIT", xb + inst.x + (24 * (int(round(inst.x/24))//8+1) if self.mux8 else 0), inst.y, bool(inst.mirror)))
        for r, c in enumerate(self.dec):
            for n in list(c.ports):
                if n in c.bus:
                    t = 16.5
                    c.wire(n, t)
                    x = c.bus[n]
                    c.rect(62, x - 0.9, t - 0.9, max(xp for xp, _ in c.ports[n]) + 0.9, t + 0.9)
                    c.square(61, x, t, 0.3)
                elif n.startswith("wl"):
                    c.wire(n, 10.5)
                    c.rect(62, c.ports[n][0][0] - 0.9, 9.6, c.w, 11.4)
                else:
                    c.wire(n, 23.1 if n.endswith("n") else 10.5)
            key = "A6_DEC%d" % r
            self.cells[key] = c.body
            self.body.extend(ref(key, x0, H * (r + r % 2), bool(r % 2)))
            self.strap_row(r * H if not r % 2 else (r + 1) * H)
            if not r % 2:
                self.strap_row(r * H, True)
            else:
                # The reflected row's supply rails touch the adjacent ones.
                self.rect(49, 1.8, r * H, self.W - 1.8, r * H + 1.2)
                self.rect(49, 1.8, (r + 1) * H - 1.2, self.W - 1.8, (r + 1) * H)
        h = H * self.num_rows
        pads = defaultdict(list)
        for n, x in self.dec[0].bus.items():
            pads[n].append((x0 + x, 0.6))
        for j in range(0 if self.mux8 else self.word_size):
            pads["bl%d" % j].append((xb + 24 * j + 2.4, h))
            pads["br%d" % j].append((xb + 24 * j + 21.6, h))
        y, _ = self.channel(pads, h + 4.2)
        if self.mux8:
            y = self.route_switches(xb, h, y)
        for i, c in enumerate(self.periph):
            pads = defaultdict(list)
            for n, points in c.ports.items():
                for x, t in points:
                    if n == "vdd":
                        c.rect(49, x - 0.6, t, x + 0.6, H)
                    else:
                        c.square(50, x, t, 0.3)
                        pads[n].append((x0 + x, y + t))
            self.strap_row(y)
            self.strap_row(y, True)
            key = "A6_LOGIC%d" % i
            self.cells[key] = c.body
            self.body.extend(ref(key, x0, y))
            y, _ = self.channel(pads, y + H + 3.6)
        # Give the enclosing P&R tool well separated top-edge signal pins.
        pads = {n: [(x0 + 6 + i * 12, None)] for i, n in enumerate(self.pins)}
        y, drops = self.channel(pads, y)
        self.height = round(y + 3, 3)
        self.width = round(self.W, 3)
        for n, x, t in drops:
            self.rect(51, x - 0.6, t - 0.6, x + 0.6, self.height)
            self.coords[n] = (x, self.height - 1.5)
        for n, x in self.bus.items():
            ts = self.trunks[n]
            assert len(ts) >= 2, (n, ts)
            self.rect(51, x - 0.6, min(ts) - 0.6, x + 0.6, max(ts) + 0.6)
        for n, x in self.strap.items():
            self.rect(51, x - 0.9, 0, x + 0.9, self.height)
            self.coords[n] = (x, 1.5)
        self.cells[self.name] = self.body

    def metadata(self):
        return dict(
            name=self.name,
            ports=self.coords,
            rows=self.num_words,
            **(dict(array_rows=self.num_rows, array_cols=self.num_cols, words_per_row=8, local_word_bits=8) if self.mux8 else {}),
            bits=self.word_size,
            inputs=self.inputs,
            outputs=self.dout,
            width=self.width,
            height=self.height,
        )

    def sp_write(self, name, lvs=False, trim=False):
        sub = [".subckt A6_BIT bl br wl vdd gnd"] + self.bit.sp + [".ends A6_BIT"]
        sub += (
            [".subckt " + self.name + " " + " ".join(self.pins) + " vdd gnd"]
            + self.lines
            + [".ends " + self.name]
        )
        Path(name).write_text("\n".join(sub) + "\n")

    def gds_write(self, name):
        gds(name, self.cells)

    def lef_write(self, name):
        from .views import abstract

        abstract(self.metadata(), Path(name))

    def verilog_write(self, name):
        from .views import verilog

        verilog(self.metadata(), Path(name))

    def save_views(self, folder):
        base = Path(folder) / self.name
        meta = self.metadata()
        self.gds_write(base.with_suffix(".gds"))
        for ext in [".sp", ".lvs.sp"]:
            self.sp_write(base.with_suffix(ext))
        base.with_suffix(".json").write_text(json.dumps(meta, indent=2))
        print("AMI06 layout", self.width, self.height, "instances", len(self.insts), flush=True)
        from .views import abstract, verilog, liberty
        from openram.characterize import run
        import os, subprocess

        abstract(meta, base)
        verilog(meta, base)
        if self.mux8:
            from openram.mux8 import qualify
            return qualify(base, meta, OPTS.openram_tech)
        if os.environ.get("AMI06_GRID", "0") == "1":
            sweep = [(l, s) for s in [0.1, 0.6, 2.4] for l in [0.01, 0.08, 0.5]]
        else:
            sweep = [(0.08, 0.6)]
        records = [run(base, l, s) for l, s in sweep]
        bounds = None
        if self.num_rows == 64 and self.word_size == 8:
            from openram.aperture import measure, collect, SLEWS

            for slew in SLEWS:
                measure(base, slew)
            bounds = collect(base)
            from openram.pulses import test

            test(base)
        liberty(meta, base, records, bounds)
        if os.environ.get("AMI06_DIVA", "1") == "1":
            subprocess.run(
                ["tcsh", OPTS.openram_tech + "verify.csh", self.name, str(base.resolve())],
                check=True,
            )
        print("AMI06_VIEWS_COMPLETE", base)
