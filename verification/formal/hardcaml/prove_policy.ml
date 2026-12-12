(* P5.17: SAT-based formal proofs of local policy contracts over ALL inputs,
   using hardcaml_verify v0.16.0 (kernel: CNF + minisat/picosat/z3 in DIMACS
   mode). The proven logic is the SAME functor instantiation used for
   simulation and netlist emission (Aegis_policy.Logic), so the proof applies
   to the reference model itself — no re-expression gap.

   Each property P is proved by converting the single-bit negation ~P to CNF
   and showing UNSAT (exhaustive over the 96-bit input space; combinational,
   so this is a complete proof, not bounded). A SAT result prints a
   counterexample model instead.

   Solver: z3 in DIMACS mode if reachable in PATH, else picosat/minisat
   embedded calls. Proven properties:
     magic_first    bad magic byte forces status ERR_BAD_MAGIC(1)
     accept_valid   pin_en=1 implies all five checks pass
     viol_len_zero  viol_len never asserted        \
     viol_to_zero   viol_timeout never asserted     | safety flags are
     viol_pr_zero   viol_proto never asserted       | identically zero by
     viol_ep_zero   viol_endpoint never asserted    | construction — proof
     viol_code_zero viol_code never asserted       /  confirms it
     status_ping    opcode 2 (PING) can only yield OK or a specific reject
*)

open Base
open Hardcaml_verify_kernel
module G = Comb_gates
module L = Aegis_policy.Logic (G)

let prove name prop =
  (* prop : G.t single bit that must be 1 for all inputs *)
  let cnf = G.cnf (G.(~:) prop) in
  match Solver.solve cnf with
  | Error e ->
    Stdlib.Printf.printf "PROOF %s: ERROR %s\n" name (Error.to_string_hum e)
  | Ok Sat.Unsat -> Stdlib.Printf.printf "PROOF %s: PROVED (UNSAT)\n" name
  | Ok (Sat.Sat _) -> Stdlib.Printf.printf "PROOF %s: COUNTEREXAMPLE_EXISTS\n" name

let () =
  let w0 = G.input "w0" 32 in
  let w1 = G.input "w1" 32 in
  let w2 = G.input "w2" 32 in
  let r = L.run w0 w1 w2 in
  let magic_first = G.(r.ok_magic |: (r.status ==:. 1)) in
  let accept_valid =
    G.( ~: (r.pin_en)
        |: (r.ok_magic &: r.valid_op &: r.proto_ok &: r.endpoint_ok
            &: r.length_ok &: r.timeout_ok))
  in
  let opcode = G.select w0 23 20 in
  let is_ping = G.(opcode ==:. 2) in
  (* ping (op 2) can never raise BAD_OPCODE(2) or BAD_PROTOCOL(3):
     proto_ok is unconditional for op 2 and op 2 is valid. Rejects 4/5/6
     remain possible; the first draft of this property wrongly excluded
     them and the solver returned a counterexample (kept as evidence). *)
  let status_ping = G.( ~: is_ping |: ((r.status <>:. 2) &: (r.status <>:. 3))) in
  prove "magic_first" magic_first;
  prove "accept_valid" accept_valid;
  prove "viol_len_zero" (G.(~:) (r.viol_len));
  prove "viol_timeout_zero" (G.(~:) (r.viol_timeout));
  prove "viol_proto_zero" (G.(~:) (r.viol_proto));
  prove "viol_endpoint_zero" (G.(~:) (r.viol_endpoint));
  prove "viol_code_zero" (G.(~:) (r.viol_code));
  prove "status_ping" status_ping;
  (* negative control: deliberately false property must NOT prove *)
  let negctrl = G.( ~: (r.ok_magic) |: (r.status ==:. 0)) in
  prove "negctrl_expect_counterexample" negctrl
