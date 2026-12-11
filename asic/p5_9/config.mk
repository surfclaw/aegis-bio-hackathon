# OpenROAD-flow-scripts design configuration: aegis_gate on IHP SG13G2.
# Block-level hard macro candidate: standard cells only, no pad ring, no
# seal ring, no DFT. Run with tools/p5_9/asic.sh.
export DESIGN_NAME     = aegis_gate
export DESIGN_NICKNAME = aegis_gate
export PLATFORM        = ihp-sg13g2

export SYNTH_HDL_FRONTEND   = slang
export VERILOG_DEFINES      = -D SYNTHESIS
export VERILOG_INCLUDE_DIRS = $(AEGIS_ROOT)/rtl/p5_9/third_party/pavona
export VERILOG_FILES        = $(addprefix $(AEGIS_ROOT)/,$(shell cat $(AEGIS_ROOT)/rtl/p5_9/files.f))
export SDC_FILE             = $(AEGIS_ROOT)/asic/p5_9/constraint.sdc

export CORE_UTILIZATION = 40
export PLACE_DENSITY    = 0.60
export TNS_END_PERCENT  = 100
export USE_FILL         = 1
