"""Exercise every way of a single physical row on the complete transistor netlist."""
import bisect
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys


def exercise(base):
    wd = base.parent / "selection"
    wd.mkdir(exist_ok=True)
    meta = json.loads(base.with_suffix(".json").read_text())
    assert (meta["array_rows"], meta["array_cols"], meta["words_per_row"]) == (32,64,8)
    raw = (base.parent / "sp_0.6_0.08/job.scs").read_text()
    deck = raw.split("Vclk0 (")[0]
    # Row 15: overwrite every lane while all seven neighbours share the wordline.
    # Cross 0x7f/0x80, reverse the read order, and deselect during attempted writes.
    ops = [("w",128,0xC3)]
    ops += [("w",120+i,(i*37)^0xA5 if i<7 else 0x69) for i in range(8)]
    ops += [("r",128,0), ("i",127,0), ("i",123,0xFF)]
    ops += [("r",120+i,0) for i in reversed(range(8))]
    ops += [("w",120+i,((i*37)^0x5A)&255 if i<7 else 0x96) for i in [0,7,1,6,2,5,3,4]]
    ops += [("r",120+i,0) for i in range(8)]
    ops += [("r",128,0), ("i",128,0), ("r",128,0)]
    period = 100
    for pin in meta["inputs"]:
        wave, last = ["0 0"], 0
        for i,(op,a,d) in enumerate(ops):
            if pin == "clk0":
                edges = [(10,1),(60,0)]
            elif pin in ("csb0","web0"):
                edges = [(1,int(op == "i" if pin == "csb0" else op == "r"))]
            else:
                v = a if pin.startswith("addr") else d
                edges = [(1,(v >> int(pin.split("_")[1])) & 1)]
            for off,val in edges:
                if val != last:
                    t = i*period + off
                    wave.append("%dn %d %dn %d" % (t,last*5,t+1,val*5))
                    last = val
        deck += "V%s (%s 0) vsource type=pwl wave=[%s]\n" % (pin,pin," ".join(wave))
    deck += "Cdout0_0 " + raw.split("Cdout0_0 ")[1].split("tr tran")[0]
    deck += "tr tran stop=%dn maxstep=1n method=gear2only\n" % (period * len(ops))
    stored = ["Xmem.Xbit_r15_c%d.s" % j for j in range(64)]
    controls = ["Xmem.ys%d" % i for i in range(8)] + ["Xmem.wl15","Xmem.wl16","Xmem.write","Xmem.gclk"]
    local = ["Xmem.lw%d_%d"%(r,w) for r in (15,16) for w in range(8)]
    controls += local
    deck += "save " + " ".join(meta["outputs"] + controls + stored) + "\n"
    (wd/"job.scs").write_text(deck)
    with (wd/"log").open("w") as out:
        subprocess.run(["spectre","-64","+aps","+mt=2","job.scs","-format","psfascii","-raw","psf"],
                       cwd=str(wd), stdout=out, stderr=subprocess.STDOUT, check=True)
    signals = defaultdict(list)
    with (wd/"psf/tr.tran.tran").open() as data:
        for line in data:
            if line.strip() == "VALUE":
                break
        for line in data:
            if line.startswith('"'):
                k,v = line.split()[:2]
                signals[k.strip('"')].append(float(v))
    def sample(net, t):
        return signals[net][bisect.bisect_left(signals["time"], t*1e-9)]
    def logic(net, t):
        v = sample(net,t)
        assert v < .5 or v > 4.5, (net,t,v)
        return int(v>4.5)
    mem = [0]*256
    result = []
    for i,(op,addr,din) in enumerate(ops):
        t = period*i+98
        if op == "w":
            mem[addr] = din
        if op != "i":
            expected = mem[addr]
        q = sum(logic(p,t)<<j for j,p in enumerate(meta["outputs"]))
        select = sum(logic("Xmem.ys%d"%j,t)<<j for j in range(8))
        wl = [logic("Xmem.wl%d"%j,t) for j in (15,16)]
        assert q == expected, (i,addr,q,expected)
        assert select == (0 if op=="i" else 1 << (addr%8)), (i,select)
        assert wl == [int(op!="i" and addr//8 == j) for j in (15,16)]
        fired = [j+120 for j,net in enumerate(local) if logic(net,t)]
        assert fired == ([] if op=="i" else [addr]), (i,fired)
        assert not any(logic(net,t-68) for net in local)
        assert logic("Xmem.write",t) == (op=="w")
        assert logic("Xmem.gclk",t-68) == (op!="i")
        assert not any(logic("Xmem.ys%d"%j,t-68) for j in range(8))
        # A half-selected low node may rise above 0.5 V during a read.
        # Record the sampled levels separately from full-swing bus tests.
        values = [sample(net,t) for net in stored]
        words = [sum(int(values[8*k+j]>2.5)<<j for j in range(8)) for k in range(8)]
        assert words == mem[120:128], (i,words,mem[120:128])
        result.append(dict(cycle=i,op=op,addr=addr,din=din,q=q,expected=expected,
                           select=select,wl=wl,local=fired,row15=words,
                           max_low=max((v for v in values if v<2.5),default=None),
                           min_high=min((v for v in values if v>2.5),default=None)))
    (wd/"checks.json").write_text(json.dumps(result,indent=2)+"\n")
    print("SELECTION_PASS",len(result),flush=True)


if __name__ == "__main__":
    exercise(Path(sys.argv[1]))
