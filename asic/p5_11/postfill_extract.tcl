# P5.11: does OpenRCX see the metal fill of the P5.10 a2 database?
# Read-only on the database; writes one SPEF to /out.
set plat /OpenROAD-flow-scripts/flow/platforms/ihp-sg13g2
read_db $::env(ODB)
set block [ord::get_db_block]
set fills [$block getFills]
puts "FILL_SHAPES [llength $fills]"
set per {}
foreach f $fills { dict incr per [[$f getTechLayer] getName] }
puts "FILL_BY_LAYER $per"
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $plat/IHP_rcx_patterns.rules
write_spef /out/refill_extract.spef
puts "EXTRACT_DONE"
