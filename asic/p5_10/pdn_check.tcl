# Read-only power-grid connectivity check on a finished database.
read_db $::env(ODB)
foreach n {VDD VSS} { puts "== check_power_grid $n"; check_power_grid -net $n }
set b [ord::get_db_block]
set d [$b getDieArea]; set c [$b getCoreArea]
puts "die_um2 [expr {[$d dx]*[$d dy]/1e6}] core_um2 [expr {[$c dx]*[$c dy]/1e6}]"
puts "PDN_DONE"
