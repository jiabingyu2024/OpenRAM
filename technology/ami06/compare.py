"""Finish the interactive Virtuoso job once Diva wrote a complete report."""

import sys, subprocess, time
from pathlib import Path

log = Path("LVS_" + sys.argv[2] + "/si.out")
with open("compare.out", "w") as f:
    p = subprocess.Popen(
        ["virtuoso", "-restore", sys.argv[1], "-log", "compare.log"],
        stdout=f,
        stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(600):
            if p.poll() is not None:
                break
            if log.exists() and "size errors" in log.read_text(errors="replace"):
                time.sleep(2)
                break
            time.sleep(1)
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
