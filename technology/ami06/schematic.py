"""Prepare an independent flat schematic for Diva from the emitted SPICE."""

import json, sys
from pathlib import Path


def net(n):
    return n + "!" if n in ("vdd", "gnd") else n


print(
    """
procedure(lineN(cv pts lbl)
 let((w) w=car(schCreateWire(cv "draw" "full" pts 0.0625 0.0625 0))
 schCreateWireLabel(cv w centerBox(w~>bBox) lbl "lowerLeft" "R0" "stick" 0.09375 nil)))
procedure(dev(cv name type x y d g s b wid)
 let((m pt)
 m=dbCreateInst(cv dbOpenCellViewByType("NCSU_Analog_Parts" type "symbol" "" "r") name list(x y) "R0")
 dbReplaceProp(m "w" "string" wid) dbReplaceProp(m "l" "string" "600n")
 foreach(term m~>master~>terminals
  pt=dbTransformPoint(centerBox(car(term~>pins)~>fig~>bBox) m~>transform)
  case(upperCase(term~>name)
   ("D" lineN(cv list(pt list(car(pt) cadr(pt)+if(type=="pmos4" then -0.375 else 0.375))) d))
   ("S" lineN(cv list(pt list(car(pt) cadr(pt)+if(type=="pmos4" then 0.375 else -0.375))) s))
   ("G" lineN(cv list(pt list(car(pt)-0.375 cadr(pt))) g))
   ("B" lineN(cv list(pt list(car(pt)+0.5 cadr(pt))) b))
   (t error("Unknown terminal %s" term~>name))))))
procedure(ports(cv name dir y)
 schCreatePin(cv dbOpenCellViewByType("basic" if(dir=="output" then "opin" else "ipin") "symbol" "" "r") name dir nil list(0 y) "R0")
 lineN(cv list(list(0 y) list(if(dir=="output" then -0.75 else 0.75) y)) name))
procedure(lp(cv n dir x y)
 let((net fig)
  net=dbMakeNet(cv n) dbCreateTerm(net n dir)
  fig=dbCreateRect(cv list("metal2" "pin") list(list(x-0.3 y-0.3) list(x+0.3 y+0.3)))
  dbCreatePin(net fig n)))
"""
)
name = sys.argv[1]
meta = json.loads(Path("../" + name + ".json").read_text())
lib = Path("../" + name + ".sp").read_text().splitlines()
assert lib[0].startswith(".subckt A6_BIT") and lib[8].startswith(".subckt " + name + " ")
bits = [l.split() for l in lib[1:7]]
idx = 0


def transistor(a, mapping):
    global idx
    if idx and idx % 500 == 0:
        print(")\nprocedure(slice%d(cv)" % (idx // 500))
    _, d, g, s, b, kind, width, length = a
    assert length == "L=0.6u"
    pins = [net(mapping.get(k, k)) for k in (d, g, s, b)]
    print(
        'dev(cv "M%d" "%smos4" %g %g "%s" "%s" "%s" "%s" "%s")'
        % (
            idx,
            "p" if kind == "ami06P" else "n",
            2 + idx % 96 * 2,
            4 - 2 * (idx // 96),
            *pins,
            width[2:],
        )
    )
    idx += 1


print("procedure(slice0(cv)")
for line in lib[9:]:
    args = line.split()
    if line.startswith("M"):
        transistor(args, {})
    elif line.startswith("X"):
        mapping = dict(zip(lib[0].split()[2:], args[1:-1]))
        mapping.update(s=args[0] + "s", sn=args[0] + "sn")
        for b in bits:
            transistor(b, mapping)
print(")")
print("procedure(makeCells() let((cv w)")
print('cv=dbOpenCellViewByType("CHECK" "%s" "schematic" "schematic" "w")' % name)
for i in range((idx + 499) // 500):
    print("slice%d(cv)" % i)
for j, k in enumerate(meta["inputs"] + meta["outputs"]):
    print(
        'ports(cv "%s" "%s" %g)'
        % (k, "output" if k in meta["outputs"] else "input", 4.5 - j * 0.75)
    )
print('printf("SCH %s %%L\\n" schCheck(cv)) dbSave(cv) dbClose(cv)' % name)
print(
    'w=deOpenCellView("CHECK" "%s" "layout" "maskLayout" nil "a") hiSetCurrentWindow(w) cv=geGetWindowCellView(w)'
    % name
)
for k, (x, y) in meta["ports"].items():
    dr = "inputOutput" if k in ["vdd", "gnd"] else "output" if k in meta["outputs"] else "input"
    print('lp(cv "%s" "%s" %g %g)' % (net(k), dr, x, y))
print(
    'dbSave(cv) ivExtract(?cell cv ?full t ?hier nil ?join nil ?rulesFromUnix t ?rulesFilePath strcat(getShellEnvVar("CDK_DIR") "/lib/UofU_TechLib_ami06/divaEXT.rul")) hiCloseWindow(w)'
)
print('))\nhiRegTimer("errset(makeCells() t) exit()" 10)')
