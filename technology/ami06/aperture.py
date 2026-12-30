"""Capture tests on the complete 64x8 or multiplexed 256x8 transistor netlist, times in ns."""

from pathlib import Path
import json, bisect, subprocess, sys
from collections import defaultdict

SLEWS = (0.1, 0.6, 2.4)
OFFSETS = (-2, -1, -0.5, 0, 0.25, 0.5, 0.75, 1, 1.5, 2, 2.5, 3, 4, 5)


def measure(base, slew):
    wd = base.parent / ("capture_%g" % slew)
    wd.mkdir(exist_ok=True)
    raw = (base.parent / "sp_0.6_0.08/job.scs").read_text()
    deck = raw.split("Vclk0 (")[0]
    meta = json.loads(base.with_suffix(".json").read_text())
    groups = {
        "word": ["wen"] + ["a%d" % i for i in range(meta["rows"].bit_length() - 1)] + ["d%d" % i for i in range(8)],
        "select": ["csn", "gclk"],
    }
    samples = []
    t = 15
    for group in groups:
        for mode in ("setup", "hold"):
            for edge in ("rise", "fall"):
                for x in OFFSETS:
                    target = int(edge == "rise") ^ int(mode == "hold")
                    samples.append((t, group, mode, edge, x, target))
                    t += 30
    half = slew / 1.2
    for pin in meta["inputs"]:
        wave = ["0 0"]
        v = 0

        def put(time, val):
            nonlocal v
            if val != v:
                wave.append("%gn %d %gn %d" % (time - half, v * 5, time + half, val * 5))
                v = val

        for time, group, mode, edge, x, target in samples:
            if pin == "clk0":
                put(time, 1)
                put(time + 15, 0)
            elif (pin == "csb0") == (group == "select"):
                put(time - 12, int(edge == "fall"))
                put(time + (-x if mode == "setup" else x), int(edge == "rise"))
            else:
                put(time - 12, 0)
        deck += "V%s (%s 0) vsource type=pwl wave=[%s]\n" % (pin, pin, " ".join(wave))
    deck += "Cdout0_0 " + raw.split("Cdout0_0 ")[1].split("tr tran")[0]
    deck += "tr tran stop=%gn maxstep=0.25n method=gear2only\n" % t
    deck += "save " + " ".join("Xmem." + k for k in groups["word"] + groups["select"]) + "\n"
    (wd / "job.scs").write_text(deck)
    with (wd / "log").open("w") as f:
        subprocess.run(
            ["spectre", "-64", "+aps", "+mt=2", "job.scs", "-format", "psfascii", "-raw", "psf"],
            cwd=str(wd),
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
        )
    traces = defaultdict(list)
    for line in (wd / "psf/tr.tran.tran").read_text().split("VALUE\n")[-1].splitlines():
        if line.startswith('"'):
            k, v = line.split()[:2]
            traces[k.strip('"')].append(float(v))
    records = []
    for time, group, mode, edge, x, target in samples:
        idx = bisect.bisect_left(traces["time"], (time + 10) * 1e-9)
        bad = []
        for node in groups[group]:
            val = traces["Xmem." + node][idx]
            if not (val > 4.5 if target ^ (node == "gclk") else val < 0.5):
                bad.append(node)
        records.append(dict(slew=slew, group=group, mode=mode, edge=edge, offset=x, bad=bad))
    (wd / "checks.json").write_text(json.dumps(records, indent=1))
    return records


def collect(base):
    bounds = {}
    for slew in SLEWS:
        rows = json.loads((base.parent / ("capture_%g" % slew) / "checks.json").read_text())
        for group in ("word", "select"):
            for mode in ("setup", "hold"):
                for edge in ("rise", "fall"):
                    cases = [
                        r for r in rows if (r["group"], r["mode"], r["edge"]) == (group, mode, edge)
                    ]
                    assert [r["offset"] for r in cases] == list(OFFSETS)
                    failures = [i for i, r in enumerate(cases) if r["bad"]]
                    idx = max(failures, default=-1) + 1
                    assert idx < len(cases) - 1, (group, mode, edge, slew)
                    key = "%s_%s" % (group, mode)
                    bound = cases[idx]["offset"]
                    print(key, edge, slew, bound)
                    bounds[key] = max(bounds.get(key, 0), bound)
    result = {k: v + 0.5 for k, v in bounds.items()}
    base.with_suffix(".aperture.json").write_text(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    base = Path(sys.argv[1])
    if len(sys.argv) > 2:
        measure(base, float(sys.argv[2]))
    else:
        print(collect(base))
