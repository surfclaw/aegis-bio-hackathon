# P5.10 additional block-level checks on a finished ORFS database.
# env: ODB SPEF SDC LIB CORNER. Read-only on the database.
set plat /OpenROAD-flow-scripts/flow/platforms/ihp-sg13g2
read_db $::env(ODB)
read_liberty $::env(LIB)
read_sdc $::env(SDC)
source $plat/setRC.tcl
read_spef $::env(SPEF)
puts "CORNER $::env(CORNER) LIB [file tail $::env(LIB)]"
puts "== check_setup"; check_setup -verbose
puts "== setup"; report_tns; report_wns; report_worst_slack -max
puts "== hold"; report_tns -min; report_wns -min; report_worst_slack -min
puts "== min period"; report_clock_min_period
puts "== recovery/removal/pulse width/slew/cap violators"
report_check_types -max_delay -min_delay -recovery -removal -min_pulse_width -max_slew -max_capacitance -max_fanout -violators
puts "== worst reset-synchroniser paths (from rst_ni)"
report_checks -from [get_ports rst_ni] -path_delay max -format full
report_checks -from [get_ports rst_ni] -path_delay min -format full
puts "== worst setup path"; report_checks -path_delay max -format full
puts "== worst hold path"; report_checks -path_delay min -format full
puts "== power (vectorless, default activity)"; report_power
puts "== antenna"; check_antennas -verbose
puts "== floating / unconnected"; report_floating_nets
puts "CHECKS_DONE"
