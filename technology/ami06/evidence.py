"""Collect small reproducibility evidence from completed runs, without PDK files."""

import hashlib, json, re, shutil, sys
from pathlib import Path


def collect(base, out):
    name = base.name
    meta = json.loads(base.with_suffix(".json").read_text())
    assert meta["name"] == name
    out.mkdir(parents=True, exist_ok=True)

    def read(p):
        return p.read_text(errors="replace")

    def cp(p, filename):
        shutil.copyfile(str(p), str(out / filename))

    digital = base.parent / "digital/run.log"
    assert "ALL_ADDRESSES_PASS %s x %s" % (meta["rows"], meta["bits"]) in read(digital)
    cp(digital, "digital.log")
    folders = sorted(base.parent.glob("diva.*"), key=lambda p: p.stat().st_mtime)
    run = folders[-1]
    imported = read(run / "import.log")
    assert not re.search(r"XSTRM-(25|36)\)", imported)
    assert re.search(r"Rectangles:\s+[1-9]\d*", imported)
    cp(run / "import.log", "import.log")
    drc = read(run / "drc.log")
    assert "Total errors found: 0\n" in drc and name + " markerShapes=0" in drc
    assert "SCH " + name + " (0 0)" in read(run / "build.log")
    cp(run / "drc.log", "drc.log")
    cp(run / "build.log", "extract.log")
    path = run / ("LVS_" + name) / "si.out"
    lvs = read(path)
    assert "The net-lists match." in lvs and re.search(r"size errors\s+0\s+0", lvs)
    cp(path, "lvs.out")
    devices = int(re.search(r"active\s+(\d+)", lvs)[1])
    metrics = json.loads(base.with_suffix(".measurements.json").read_text())
    for r in metrics:
        p = base.parent / ("sp_%g_%g" % (r["slew"], r["load"]))
        assert "spectre completes with 0 errors" in read(p / "log")
        assert json.loads(read(p / "metrics.json")) == r
        cp(p / "log", p.name + ".log")
    cp(base.with_suffix(".measurements.json"), "measurements.json")
    hashes = {}
    for ext in [".gds", ".lef", ".sp", ".lvs.sp", ".v", ".lib", ".json"]:
        p = base.with_suffix(ext)
        hashes[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    if name == "OR6_64x8":
        from aperture import collect as capture_bounds, SLEWS

        f = base.with_suffix(".aperture.json")
        bounds = json.loads(read(f))
        assert capture_bounds(base) == bounds
        cp(f, "aperture.json")
        pulse = base.parent / "pulses"
        assert "spectre completes with 0 errors" in read(pulse / "log")
        rows = json.loads(read(pulse / "checks.json"))
        assert len(rows) == 66 and all(r["ok"] for r in rows if min(r["high"], r["low"]) >= 16)
        cp(pulse / "checks.json", "pulses.json")
        cp(pulse / "log", "pulses.log")
        for slew in SLEWS:
            p = base.parent / ("capture_%g" % slew)
            assert "spectre completes with 0 errors" in read(p / "log")
            cp(p / "log", p.name + ".log")
            cp(p / "checks.json", p.name + ".json")
        hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    record = dict(
        macro=name,
        rows=meta["rows"],
        bits=meta["bits"],
        width=meta["width"],
        height=meta["height"],
        lvs_instances=devices,
        spectre_points=len(metrics),
        sha256=hashes,
    )
    (out / "summary.json").write_text(json.dumps(record, indent=2) + "\n")
    print(name, devices, len(metrics))


if __name__ == "__main__":
    src, dest = map(Path, sys.argv[1:3])
    for d in sys.argv[3:] or ("16", "32", "64", "128", "256"):
        macro = "OR6_" + d + "x8"
        collect(src / macro / macro, dest / macro)
