"""Nominal full transistor transient with estimated BL loads and real output load."""

from pathlib import Path
from collections import defaultdict
import sys, os, subprocess, json, bisect


def run(base, load=0.08, slew=0.6, period=100):
    meta = json.loads(base.with_suffix(".json").read_text())
    n = meta["bits"]
    last = meta["rows"] - 1
    rows, cols = meta.get("array_rows", last + 1), meta.get("array_cols", n)
    data_mask = (1 << n) - 1
    a = 0x55 & data_mask
    b = a ^ data_mask
    ops = [
        ("w", 0, a),
        ("w", last, b),
        ("r", 0, a),
        ("r", last, b),
        ("w", last, a),
        ("r", last, a),
        ("w", 0, b),
        ("r", 0, b),
        ("r", last, a),
        ("i", 0, 0),
        ("i", last, b),
        ("i", 0, a),
        ("w", last, b),
        ("i", 0, 0),
        ("i", last, a),
        ("r", last, b),
        ("i", last, b),
        ("i", last, b),
    ]
    wd = base.parent / ("sp_%g_%g" % (slew, load))
    wd.mkdir(exist_ok=True)
    cdk = os.getenv("AMI06_CDK", "/opt/PDK/ncsu-cdk-1.6.0.beta")
    deck = "simulator lang=spectre\n"
    for k in "NP":
        deck += 'include "%s/models/spectre/standalone/ami06%s.m"\n' % (cdk, k)
    deck += "simulator lang=spice\n"
    net = base.with_suffix(".sp").read_text().splitlines()
    deck += "\n".join(net[:-1]) + "\n"
    for j in range(cols):
        for k in ("bl", "br"):
            deck += "C%s%d %s%d gnd %gp\n" % (k, j, k, j, 0.0001392 * (36.6 * rows + 300))
    if "array_cols" in meta:
        for j in range(n):
            for k in ("ml","mr"):
                deck += "C%s%d %s%d gnd 0.30p\n" % (k,j,k,j)
        for j in range(rows):
            deck += "Cwl%d wl%d gnd 0.24p\n" % (j,j)
            for way in range(8):
                deck += "Clw%d_%d lw%d_%d gnd 0.03p\n" % (j,way,j,way)
        # Vertical select taps cross the full array height.
        for way in range(8):
            deck += "Cys%d ys%d gnd 0.17p\n" % (way,way)
    deck += net[-1] + "\nsimulator lang=spectre\n"
    deck += "opts options temp=27 reltol=1e-4 iabstol=1e-13\nVdd (v 0) vsource dc=5\n"
    ports = meta["inputs"] + meta["outputs"]
    deck += "Xmem (" + " ".join(ports) + " v 0) " + base.name + "\n"
    dt = slew / 0.6
    for k in meta["inputs"]:
        pattern = []
        for j, (op, addr, word) in enumerate(ops):
            t = period * j
            if k == "clk0":
                pattern.extend([(t + 10, 1), (t + 10 + period / 2, 0)])
                continue
            val = (
                op == "i"
                if k == "csb0"
                else (
                    op != "w"
                    if k == "web0"
                    else ((addr if k.startswith("addr") else word) >> int(k.split("_")[1])) & 1
                )
            )
            pattern.append((t + 1, int(val)))
        v = 0
        deck += "V" + k + " (" + k + " 0) vsource type=pwl wave=[0 0"
        for t, d in pattern:
            if d == v:
                continue
            deck += " %gn %d %gn %d" % (t, 5 * v, t + dt, 5 * d)
            v = d
        deck += "]\n"
    for k in meta["outputs"]:
        deck += "C" + k + " (" + k + " 0) capacitor c=%gp\n" % load
    for r in range(rows):
        for j in range(cols):
            deck += "ic Xmem.Xbit_r%d_c%d.s=0 Xmem.Xbit_r%d_c%d.sn=5\n" % (r, j, r, j)
    deck += "tr tran stop=%gn maxstep=1n method=gear2only\n" % (period * len(ops))
    deck += (
        "save "
        + " ".join(ports)
        + " Vdd:p Vclk0:p Vcsb0:p Vweb0:p Vaddr0_0:p Vdin0_0:p Xmem.bl0 Xmem.br0 Xmem.wl0 Xmem.write Xmem.en Xmem.Xbit_r0_c0.s\n"
    )
    (wd / "job.scs").write_text(deck)
    with (wd / "log").open("w") as f:
        subprocess.run(
            ["spectre", "-64", "+aps", "+mt=2", "job.scs", "-format", "psfascii", "-raw", "psf"],
            cwd=str(wd),
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
        )
    d = defaultdict(list)
    for line in (wd / "psf/tr.tran.tran").read_text().split("VALUE\n")[-1].splitlines():
        if line.startswith('"'):
            k, v = line.split()[:2]
            d[k.strip('"')].append(float(v) * (1e9 if k == '"time"' else 1))
    ts = d["time"]

    def at(k, t):
        return d[k][bisect.bisect_left(ts, t)]

    def cross(k, t, high, v):
        z = d[k]
        for i in range(bisect.bisect_left(ts, t), len(ts) - 1):
            if ts[i] > t + period * 0.48:
                break
            if z[i] < v <= z[i + 1] if high else z[i] > v >= z[i + 1]:
                return ts[i] + (v - z[i]) / (z[i + 1] - z[i]) * (ts[i + 1] - ts[i])
        raise ValueError((k, t, v))

    def integrate(k, start, stop):
        vs = d[k]
        return -sum(
            (vs[i] + vs[i - 1]) * 0.5 * (ts[i] - ts[i - 1])
            for i in range(bisect.bisect_right(ts, start), bisect.bisect_left(ts, stop))
        )

    out = defaultdict(list)
    energies = []
    for j, (op, addr, word) in enumerate(ops):
        t = period * j
        y = [at(k, t + period - 1) for k in meta["outputs"]]
        print(op, addr, word, [round(v, 2) for v in y], flush=True)
        power = integrate("Vdd:p", t, t + period - 0.01) * 5000
        energies.append(power)
        if op == "r":
            assert all((v > 4.5 if (word >> i) & 1 else v < 0.5) for i, v in enumerate(y)), (j, y)
            out["read_pj"].append(power)
            if ops[j - 1][2] != word and ops[j - 1][0] == "r":
                for i, k in enumerate(meta["outputs"]):
                    high = bool(word >> i & 1)
                    edge = "rise" if high else "fall"
                    st = t + 10 + period / 2
                    out[edge].append(cross(k, st, high, 2.5) - st - dt / 2)
                    out[edge + "_slew"].append(abs(cross(k, st, high, 4) - cross(k, st, high, 1)))
        if op == "w" and j:
            out["write_pj"].append(power)
        if op == "i":
            if ops[j - 1][0] == "i":
                out["idle_pj"].append(power)
            else:
                out[ops[j - 1][0] + "_recovery_pj"].append(power)
    for k in ["clk0", "csb0", "web0", "addr0_0", "din0_0"]:
        vals = [
            integrate("V" + k + ":p", j * period + 0.5, j * period + 25) * 200
            for j in range(len(ops))
            if at(k, j * period + 22) > 4 and at(k, j * period + 0.3) < 1
        ]
        out[k + "_pf"] = vals
    summary = {k: max(v) for k, v in out.items() if v}
    for tag, op in [("r", "read"), ("w", "write")]:
        # Conservatively add only the excess over steady idle to isolated requests.
        summary[op + "_pj"] = max(
            summary[op + "_pj"],
            max(
                energies[i - 1] + energies[i] - summary["idle_pj"]
                for i in range(1, len(ops))
                if ops[i][0] == "i" and ops[i - 1][0] == tag
            ),
        )
    summary["cycle_pj"] = energies
    summary.update(load=load, slew=slew, period=period)
    (wd / "metrics.json").write_text(json.dumps(summary, indent=2))
    print("SPECTRE_PASS", summary, flush=True)
    return summary


if __name__ == "__main__":
    run(Path(sys.argv[1]), *map(float, sys.argv[2:]))
