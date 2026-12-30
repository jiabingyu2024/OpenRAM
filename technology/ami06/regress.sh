#!/bin/bash
# Run from the checkout root in a Cadence session with an authenticated DISPLAY.
set -euo pipefail
source technology/ami06/env.sh
export PATH=/opt/EDA/cadence/INCISIVE152/tools/bin:/opt/EDA/cadence/SPECTRE181/tools/bin:$PATH
export AMI06_OUT=${AMI06_OUT:-release} AMI06_DIVA=1 BITS=8
: "${DISPLAY:?Virtuoso requires DISPLAY}"
for cmd in python3.6 python3 irun spectre tcsh; do command -v "$cmd"; done
if [ "${AMI06_WPR:-1}" = 8 ]; then
    if [ "$#" -gt 1 ] || [ "${1:-256}" != 256 ]; then exit 2; fi
    export DEPTH=256
    name=OR6_256x8_LP_M8
    test ! -e "$AMI06_OUT/$name" || { echo "Choose an empty AMI06_OUT"; exit 1; }
    python3.6 sram_compiler.py technology/ami06/config.py
    python3.6 technology/ami06/test.py "$AMI06_OUT/$name/$name"
    python3.6 technology/ami06/evidence.py "$AMI06_OUT" "$AMI06_OUT/proof" "$name"
    exit
fi
if [ "$#" -eq 0 ]; then set -- 16 32 64 128 256; fi
for d in "$@"; do
    export DEPTH="$d" AMI06_GRID=0
    if [ "$d" = 64 ]; then export AMI06_GRID=1; fi
    python3.6 sram_compiler.py technology/ami06/config.py
    name="OR6_${d}x8"
    python3.6 technology/ami06/test.py "$AMI06_OUT/$name/$name"
done
python3.6 technology/ami06/evidence.py "$AMI06_OUT" "$AMI06_OUT/proof" "$@"
