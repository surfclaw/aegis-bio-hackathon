(* Emit the Hardcaml AEGIS policy reference as Verilog (stdout). *)
open Hardcaml

let () = Rtl.print Rtl.Language.Verilog Aegis_policy.circuit
