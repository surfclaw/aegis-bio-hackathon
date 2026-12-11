(* Emit the P5.6 recovery reference (or a named negative-control variant). *)
open Hardcaml

let () =
  let v = if Array.length Sys.argv > 1 then Sys.argv.(1) else "good" in
  Rtl.print Rtl.Language.Verilog
    (match v with
     | "uart" -> Aegis_recovery.create ~worker:1 Aegis_recovery.Good
     | "spi" -> Aegis_recovery.create ~worker:3 Aegis_recovery.Good
     | _ -> Aegis_recovery.create (Aegis_recovery.mutant_of_string v))
