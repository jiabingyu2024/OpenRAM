"""Write co-named abstract, event model and nominal Spectre timing view."""

import json
from pathlib import Path


def abstract(m, base):
    name = m["name"]
    w, h = m["width"], m["height"]
    lef = [
        "MACRO " + name,
        "  CLASS BLOCK ;",
        "  ORIGIN 0 0 ;",
        "  SIZE %g BY %g ;" % (w, h),
        "  SYMMETRY X Y ;",
    ]
    for n, (x, y) in m["ports"].items():
        use = {"vdd": "POWER", "gnd": "GROUND"}.get(n, "SIGNAL")
        dr = "INOUT" if use != "SIGNAL" else "OUTPUT" if n in m["outputs"] else "INPUT"
        lef += [
            "  PIN " + n,
            "    DIRECTION " + dr + " ;",
            "    USE " + use + " ;",
            "    PORT",
            "      LAYER metal2 ;",
            "      RECT %g %g %g %g ;" % (x - 0.6, y - 1.5, x + 0.6, y + 1.5),
            "    END",
            "  END " + n,
        ]
    lef += [
        "  OBS",
        "    LAYER metal1 ;",
        "    RECT 0 0 %g %g ;" % (w, h),
        "    LAYER metal2 ;",
        "    RECT 0 3 %g %g ;" % (w, h - 3),
        # The two M2 supply rails continue to the upper edge. Do not
        # expose them to the signal router through the top pin window.
        "    RECT 0 %g 12 %g ;" % (h - 3, h),
        "    RECT 12 0 %g 3 ;" % w,
        "    LAYER metal3 ;",
        "    RECT 0 0 %g %g ;" % (w, h),
        "  END",
        "END " + name,
        "END LIBRARY",
    ]
    base.with_suffix(".lef").write_text("\n".join(lef) + "\n")


def verilog(m, base):
    n = m["bits"]
    a = m["rows"].bit_length() - 1

    def bus(name, w):
        return "{" + ",".join(name + str(j) for j in reversed(range(w))) + "}"

    v = [
        "`timescale 1ns/1ps",
        "module "
        + m["name"]
        + "(input "
        + ",".join(m["inputs"])
        + ",output "
        + ",".join(m["outputs"])
        + ");",
        "reg [%d:0] mem [0:%d];" % (n - 1, m["rows"] - 1),
        "reg [%d:0] a; reg [%d:0] data,q; reg cs,wr;" % (a - 1, n - 1),
        "always @(posedge clk0) begin",
        "  cs <= !csb0; wr <= !web0; a <= "
        + bus("addr0_", a)
        + "; data <= "
        + bus("din0_", n)
        + ";",
        "end",
        "always @(negedge clk0) if (cs) begin",
        "  if (wr) begin mem[a] <= data; q <= data; end",
        "  else q <= mem[a];",
        "end",
        "assign " + bus("dout0_", n) + " = q;",
        "specify",
    ]
    for k in m["outputs"]:
        v.append("  (negedge clk0 => (%s +: q[%s])) = (0,0);" % (k, k.split("_")[1]))
    for k in m["inputs"][1:]:
        for edge in ("posedge", "negedge"):
            v.append("  $setuphold(posedge clk0, %s %s, 0, 0);" % (edge, k))
    base.with_suffix(".v").write_text("\n".join(v + ["endspecify", "endmodule", ""]))


def liberty(m, base, records, bounds=None):
    ss = sorted(set(r["slew"] for r in records))
    ll = sorted(set(r["load"] for r in records))
    lut = {(r["slew"], r["load"]): r for r in records}
    ref = lut[0.6, 0.08]

    def csv(seq):
        return '"' + ",".join("%.7g" % f for f in seq) + '"'

    def vals(k):
        return ",".join(csv(lut[s, l][k] for l in ll) for s in ss)

    head = """library (OR6_A06) {
 technology(cmos);
 pulling_resistance_unit : "1kohm";
 delay_model : table_lookup;
 voltage_map(vdd,5.0);
 voltage_map(gnd,0.0);
 time_unit : "1ns";
 voltage_unit : "1V";
 current_unit : "1mA";
 leakage_power_unit : "1nW";
 capacitive_load_unit (1,pf);
 nom_voltage : 5.0;
 nom_temperature : 27;
 nom_process : 1;
 operating_conditions (ami06_typ) { process : 1.0; voltage : 5; temperature : 27; }
 default_operating_conditions : ami06_typ;
 default_max_transition : 2.4;
 input_threshold_pct_rise : 50;
 input_threshold_pct_fall : 50;
 output_threshold_pct_rise : 50;
 output_threshold_pct_fall : 50;
 slew_lower_threshold_pct_rise : 20;
 slew_upper_threshold_pct_rise : 80;
 slew_lower_threshold_pct_fall : 20;
 slew_upper_threshold_pct_fall : 80;
 lu_table_template (or_delay) { variable_1 : input_net_transition; variable_2 : total_output_net_capacitance; index_1 (%s); index_2 (%s); }
 cell (%s) { area : %.6f; dont_use : true;
 pg_pin(vdd) { pg_type : primary_power; voltage_name : vdd; }
 pg_pin(gnd) { pg_type : primary_ground; voltage_name : gnd; }
""" % (
        csv(ss),
        csv(ll),
        m["name"],
        m["width"] * m["height"],
    )
    data = [head]
    for n in m["inputs"]:
        key = n.split("_")[0] + ("_0" if "_" in n else "") + "_pf"
        cap = max(r[key] for r in records)
        data.append(" pin(%s) { direction : input; capacitance : %.7g;" % (n, cap))
        if n == "clk0":
            data.append(" clock : true;")
            # Charge one complete measured cycle per rising edge.
            for cond, k in [("csb0", "idle"), ("!csb0 & !web0", "write"), ("!csb0 & web0", "read")]:
                data.append(
                    ' internal_power() { when : "%s"; rise_power(scalar) { values("%.7g"); } fall_power(scalar) { values("0"); } }'
                    % (cond, ref[k + "_pj"])
                )
        else:
            # Only 64x8 has measured constraints. Other geometries retain estimates.
            group = "select" if n == "csb0" else "word"
            for mode, default in [("setup", 5), ("hold", 3)]:
                value = bounds[group + "_" + mode] if bounds else default
                data.append(' timing() { related_pin : "clk0"; timing_type : %s_rising;' % mode)
                for edge in ["rise", "fall"]:
                    data.append('  %s_constraint(scalar) { values("%g"); }' % (edge, value))
                data.append(" }")
        data.append(" }")
    for n in m["outputs"]:
        data.append(" pin(%s) { direction : output; max_capacitance : 0.5;" % n)
        data.append(
            '  timing() { related_pin : "clk0"; timing_type : falling_edge; timing_sense : non_unate;'
        )
        for edge in ["rise", "fall"]:
            data.append("  cell_%s(or_delay) { values(%s); }" % (edge, vals(edge)))
            data.append("  %s_transition(or_delay) { values(%s); }" % (edge, vals(edge + "_slew")))
        data.append(" } }")
    base.with_suffix(".lib").write_text("\n".join(data + ["}}", ""]))
    base.with_suffix(".measurements.json").write_text(json.dumps(records, indent=2))
