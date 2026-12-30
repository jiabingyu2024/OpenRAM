#!/bin/tcsh
setenv TERM xterm
setenv LOCAL_CADSETUP /opt/EDA/setup/IC_Design_F26
source /opt/EDA/setup/IC_Design_F26/cadence/setup-ncsu
set root=$cwd
setenv TOP $1
set parent=$root/output/$1
if ($#argv == 2) then
    if ("$2" != "drc") set parent=$2:h
endif
set folder=`mktemp -d $parent/diva.XXXXXX`
echo $folder
cd $folder
ln -s $CDK_DIR/.cdsinit .
ln -s $CDK_DIR/cdssetup/cdsLibMgr.il .
echo "SOFTINCLUDE $SYSTEM_CDS_LIB_DIR/cds.lib" > cds.lib
echo "SOFTINCLUDE $CDK_DIR/cdssetup/cds.lib" >> cds.lib
echo "DEFINE UofU_TechLib_ami06 $CDK_DIR/lib/UofU_TechLib_ami06" >> cds.lib
strmin -library CHECK -attachTechFileOfLib UofU_TechLib_ami06 -strmFile ../$1.gds -case preserve -layerMap $root/technology/ami06/in.map -logFile import.log > import.out
if ($status != 0) exit 1
# An invalid layer map can leave only empty instances while strmin returns 0.
grep -Eq 'XSTRM-(25|36)\)' import.log
if ($status == 0) exit 1
grep -Eq 'Rectangles:[[:space:]]+[1-9][0-9]*' import.log
if ($status != 0) exit 1
virtuoso -restore $root/technology/ami06/drc.il -log drc.log > drc.out
grep -E 'Total errors|MARKER|END_DRC|Error' drc.log | head -15
grep -q 'Total errors found: 0$' drc.log || exit 1
grep -q 'markerShapes=0$' drc.log || exit 1
if ($#argv == 2) then
    if ("$2" == "drc") exit 0
endif
setenv CELL $1
python3 $root/technology/ami06/schematic.py $1 > build.il
if ($status != 0) exit 1
virtuoso -restore build.il -log build.log > build.out
grep -Fq "SCH $1 (0 0)" build.log || exit 1
grep -E 'SCH |Error|error' build.log | tail -6
python3 $root/technology/ami06/compare.py $root/technology/ami06/lvs.il $1
if ($status != 0) exit 1
grep -E 'net-lists|size errors|mismatch' LVS_$1/si.out | tail -6
grep -Fq 'The net-lists match.' LVS_$1/si.out || exit 1
grep -Eq 'size errors +0 +0' LVS_$1/si.out || exit 1
echo DIVA_PASS
