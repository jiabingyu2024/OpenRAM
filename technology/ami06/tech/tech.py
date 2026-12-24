"""AMI C5N, NCSU CDK three metal, dimensions in microns."""

import os
from openram import drc as d

tech_modules = d.module_type()
tech_modules["bitcell_1port"] = "ami_bit"
cell_properties = d.cell_properties()
layer_properties = d.layer_properties()
GDS = dict(unit=(0.001, 1e-9), zoom=0.5)
lef_units = 1000
layer = {
    k: (v, 0)
    for k, v in dict(
        nwell=42,
        active=43,
        pimplant=44,
        nimplant=45,
        poly=46,
        poly_contact=25,
        active_contact=25,
        m1=49,
        via1=50,
        m2=51,
        via2=61,
        m3=62,
        text=63,
        boundary=63,
    ).items()
}
layer_names = dict(zip(layer, layer))
layer_names.update(
    m1="metal1", m2="metal2", m3="metal3", via1="via", poly_contact="cc", active_contact="cc"
)
preferred_directions = dict(active="V", poly="V", m1="H", m2="V", m3="H")
layer_indices = dict(active=0, poly=0, m1=1, m2=2, m3=3)
poly_stack = ("poly", "poly_contact", "m1")
active_stack = ("active", "active_contact", "m1")
m1_stack = ("m1", "via1", "m2")
m2_stack = ("m2", "via2", "m3")
power_grid = m2_stack
lef_rom_interconnect = ["m1", "m2", "m3"]
feol_stacks = [active_stack, poly_stack]
beol_stacks = [m1_stack, m2_stack]
layer_stacks = feol_stacks + beol_stacks
drc = d.design_rules("ami06")
for k, v in dict(
    grid=0.15,
    minwidth_tx=1.5,
    minlength_channel=0.6,
    minwidth_poly=0.6,
    minwidth_m1=0.9,
    minwidth_m2=0.9,
    minwidth_m3=1.5,
    m1_to_m1=0.9,
    m2_to_m2=0.9,
    m3_to_m3=0.9,
).items():
    drc[k] = v
drc_name = lvs_name = pex_name = None
# Compatibility constants for OpenRAM logical_effort imports only.
# This backend measures timing using Spectre, never the logical-effort model.
parameter = dict(min_tx_size=1.5, beta=2, min_inv_para_delay=1, le_tau=1, cap_relative_per_ff=1)
cdk = os.getenv("AMI06_CDK", "/opt/PDK/ncsu-cdk-1.6.0.beta")
spice = dict(
    nmos="ami06N",
    pmos="ami06P",
    nom_supply_voltage=5,
    nom_temperature=27,
    supply_voltages=[5.0],
    temperatures=[27],
    nom_threshold=1.3,
    fet_models={"TT": [cdk + "/models/spectre/standalone/ami06" + s + ".m" for s in "NP"]},
)


# Use a pitch-matched 3M bank instead of the default 4M channel router.
def bank_implementation(name, config):
    from openram.custom.bank import Bank

    return Bank(name, config)
