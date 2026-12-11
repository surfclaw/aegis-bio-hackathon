# P5.11: why P5.9 reported 5.01 ns and P5.10 2.83 ns for the same database.
# env: ODB SPEF SDC LIB CORNER. Read-only.
set plat /OpenROAD-flow-scripts/flow/platforms/ihp-sg13g2
read_db $::env(ODB)
read_liberty $::env(LIB)
read_sdc $::env(SDC)
source $plat/setRC.tcl
read_spef $::env(SPEF)
puts "CORNER $::env(CORNER)"
puts "== reg-to-reg only (P5.10 command)"; report_clock_min_period
puts "== with port paths (ORFS report_metrics command)"; report_clock_min_period -include_port_paths
puts "== worst slack max"; report_worst_slack -max
puts "== worst reg-to-reg setup path"
report_checks -path_delay max -from [all_registers -clock_pins] -to [all_registers -data_pins] -format full
puts "== worst setup path overall"; report_checks -path_delay max -format full
puts "== unconstrained endpoints"; report_checks -unconstrained -path_delay max -group_path_count 3 -format end
puts "== check_setup"; check_setup -verbose
puts "== max fanout / slew / cap"; report_check_types -max_slew -max_capacitance -max_fanout -violators
puts "CHECKS_DONE"
