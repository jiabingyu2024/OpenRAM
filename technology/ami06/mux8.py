"""Qualification flow for 32-row, 64-column single-bank SRAM."""
import subprocess
from concurrent.futures import ThreadPoolExecutor
from openram.characterize import run


def qualify(base, meta, tech):
    from openram.selection import exercise
    from openram.pulses import test
    from openram.aperture import measure, collect, SLEWS

    def physical():
        subprocess.run(["tcsh", tech+"verify.csh", base.name, str(base.resolve())], check=True)

    with ThreadPoolExecutor(max_workers=6) as pool:
        diva = pool.submit(physical)
        nominal = run(base)
        diva.result()
        samples = {(0.6,0.08): nominal}
        checks = [pool.submit(exercise, base), pool.submit(test, base)]
        captures = [pool.submit(measure,base,s) for s in SLEWS]
        jobs = {(s,l): pool.submit(run, base, l, s) for s in SLEWS for l in (0.01,0.08,0.5)
                if (s,l) not in samples}
        for point, job in jobs.items():
            samples[point] = job.result()
        for job in captures + checks:
            job.result()
    from openram.custom.views import liberty
    liberty(meta, base, [samples[k] for k in sorted(samples)], collect(base))
    print("AMI06_VIEWS_COMPLETE", base)
