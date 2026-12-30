"""Full-bank pulse-width and period sweep at 0.6 ns slew and 80 fF."""

from pathlib import Path
import json, bisect, subprocess, sys
from collections import defaultdict


def test(base):
    wd = base.parent / "pulses"
    wd.mkdir(exist_ok=True)
    raw = (base.parent / "sp_0.6_0.08/job.scs").read_text()
    deck = raw.split("Vclk0 (")[0]
    meta = json.loads(base.with_suffix(".json").read_text())
    cycles = []
    t = 15
    # For each point write complementary words, read both, then reverse data.
    widths = [16, 12, 10, 9, 8, 7, 6, 5, 4, 3, 2]
    if meta.get("words_per_row") == 8:
        widths = [20, 16, 12, 10, 8]
    for mode in ["high", "low", "both"]:
        for width in widths:
            high = 20 if mode == "low" else width
            low = 20 if mode == "high" else width
            for j in range(4):
                cycles.append(
                    (
                        t,
                        high,
                        low,
                        j // 2,
                        j % 2,
                        0x55 if (j % 2) ^ (len(cycles) // 4 % 2) else 0xAA,
                        mode,
                        width,
                    )
                )
                t += high + low
    for pin in meta["inputs"]:
        wave = ["0 0"]
        v = 0

        def put(time, val):
            nonlocal v
            if val != v:
                wave.append("%gn %d %gn %d" % (time - 0.5, v * 5, time + 0.5, val * 5))
                v = val

        for time, hi, lo, read, addr, value, _, _ in cycles:
            if pin == "clk0":
                put(time, 1)
                put(time + hi, 0)
            else:
                val = (
                    0
                    if pin == "csb0"
                    else (
                        read
                        if pin == "web0"
                        else addr if pin.startswith("addr") else value >> int(pin.split("_")[1]) & 1
                    )
                )
                put(time - min(5, (hi + lo) * 0.5), val)
        deck += "V%s (%s 0) vsource type=pwl wave=[%s]\n" % (pin, pin, " ".join(wave))
    deck += "Cdout0_0 " + raw.split("Cdout0_0 ")[1].split("tr tran")[0]
    deck += "tr tran stop=%gn maxstep=0.15n method=gear2only\n" % t
    deck += "save " + " ".join(meta["outputs"]) + "\n"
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
    checks = []
    for time, hi, lo, read, addr, value, mode, width in cycles:
        if not read:
            continue
        idx = bisect.bisect_left(traces["time"], (time + hi + lo - 0.6) * 1e-9)
        q = [traces[k][idx] for k in meta["outputs"]]
        passed = all((v > 4.5 if (value >> i) & 1 else v < 0.5) for i, v in enumerate(q))
        checks.append(dict(mode=mode, high=hi, low=lo, addr=(meta["rows"] - 1) * addr, value=value, ok=passed, q=q))
        print(mode, hi, lo, addr, passed)
    (wd / "checks.json").write_text(json.dumps(checks, indent=1))
    assert all(c["ok"] for c in checks if min(c["high"], c["low"]) >= 16)


if __name__ == "__main__":
    test(Path(sys.argv[1]))
