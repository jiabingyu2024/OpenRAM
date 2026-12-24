"""Exercise all addresses, aliasing, chip deselection and adjacent writes in Incisive."""

from pathlib import Path
import json, sys, subprocess

base = Path(sys.argv[1]).resolve()
m = json.loads(base.with_suffix(".json").read_text())
n, w = m["rows"], m["bits"]
a = n.bit_length() - 1
tb = """`timescale 1ns/1ps
module check;
parameter W=%d, N=%d, A=%d;
reg clk,csb,web;
reg [A-1:0] addr;
reg [W-1:0] din;
wire [W-1:0] dout;
integer j,p;
%s dut(clk,csb,web,%s);
task req;
 input disable_chip,wbar;
 input [A-1:0] x;
 input [W-1:0] data;
 begin
   csb=disable_chip;web=wbar;addr=x;din=data;
   #10 clk=1; #12 addr=~x; din=~data; #38 clk=0; #39;
   if(!csb && web && dout!==data) begin
     $display("FAIL addr=%%d got=%%h want=%%h",x,dout,data);$finish;
   end
   #1;
 end
endtask
initial begin
 clk=0;
 for(p=0;p<2;p=p+1) begin
   for(j=0;j<N;j=j+1) req(0,0,j,(j*53)^(p?8'haa:8'h55));
   for(j=N-1;j>=0;j=j-1) begin
     req(1,0,j,~((j*53)^(p?8'haa:8'h55)));
     req(0,1,j,(j*53)^(p?8'haa:8'h55));
   end
 end
 $display("ALL_ADDRESSES_PASS %%0d x %%0d",N,W);$finish;
end
endmodule
""" % (
    w,
    n,
    a,
    base.name,
    ",".join(
        k + "[" + str(i) + "]"
        for k, count in [("addr", a), ("din", w), ("dout", w)]
        for i in range(count)
    ),
)
wd = base.parent / "digital"
wd.mkdir(exist_ok=True)
(wd / "check.v").write_text(tb)
with (wd / "run.log").open("w") as f:
    subprocess.run(
        ["irun", "-64bit", "-clean", str(base) + ".v", "check.v", "-top", "check"],
        cwd=str(wd),
        stdout=f,
        stderr=subprocess.STDOUT,
        check=True,
    )
assert "ALL_ADDRESSES_PASS" in (wd / "run.log").read_text()
print("ALL_ADDRESSES_PASS", n, w)
