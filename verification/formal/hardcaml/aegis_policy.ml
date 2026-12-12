(* AEGIS-BIO spec v1.1.0 policy reference FSM in Hardcaml.
   Combinational policy decision over the 3-word transaction header.
   Mirrors spec/transaction_spec.json policy_rules and the firmware policy
   chain in sw/aegis_spi/main.c / sw/aegis_uart/main.c.
   This is a REFERENCE model: it does not model pins, timing or the BIO
   hardware. Status codes match the spec exactly.

   P5.17: the decision logic is functorized over Hardcaml.Comb.S so the SAME
   source is instantiated (a) with Signal for simulation/netlist emission and
   (b) with Hardcaml_verify_kernel.Comb_gates for SAT-based formal proofs in
   prove_policy.ml. Behavior is unchanged: the regression sim and emitted
   verilog are byte-identical. *)

open Hardcaml
open Signal

module Logic (S : Hardcaml.Comb.S) = struct
  open S

  type result =
    { status : S.t
    ; pin_en : S.t
    ; viol_len : S.t
    ; viol_timeout : S.t
    ; viol_proto : S.t
    ; viol_endpoint : S.t
    ; viol_code : S.t
    ; ok_magic : S.t
    ; valid_op : S.t
    ; proto_ok : S.t
    ; endpoint_ok : S.t
    ; length_ok : S.t
    ; timeout_ok : S.t
    }

  let run w0 w1 w2 =
    let magic_b  = select w0 31 24 in
    let opcode   = select w0 23 20 in
    let proto    = select w0 19 16 in
    let endpoint = select w0 15 12 in
    let length   = select w1 15 0 in
    let timeout_q = w2 in
    let ok_magic   = magic_b ==:. 0xA5 in
    let valid_op   = (opcode ==:. 1) |: (opcode ==:. 2) |: (opcode ==:. 3) in
    let proto_ok   =
      ((opcode ==:. 1) &: (proto ==:. 0))
      |: ((opcode ==:. 3) &: (proto ==:. 1))
      |: (opcode ==:. 2)
    in
    let endpoint_ok =
      ((opcode ==:. 1) &: (endpoint ==:. 0))
      |: ((opcode ==:. 3) &: (endpoint ==:. 1))
      |: ((opcode ==:. 2) &: (endpoint ==:. 0))
    in
    let length_ok =
      ((((opcode ==:. 1) |: (opcode ==:. 3)) &: (length <>:. 0) &: (length <=:. 16))
      |: ((opcode ==:. 2) &: (length ==:. 0)))
    in
    let timeout_ok = timeout_q <=:. 1_000_000 in
    let c1 = ~: ok_magic in
    let c2 = ok_magic &: ~: valid_op in
    let c3 = ok_magic &: valid_op &: ~: proto_ok in
    let c4 = ok_magic &: valid_op &: proto_ok &: ~: endpoint_ok in
    let c5 = ok_magic &: valid_op &: proto_ok &: endpoint_ok &: ~: length_ok in
    let c6 = ok_magic &: valid_op &: proto_ok &: endpoint_ok &: length_ok &: ~: timeout_ok in
    let st_bad_magic    = of_int ~width:8 1 in
    let st_bad_opcode   = of_int ~width:8 2 in
    let st_bad_protocol = of_int ~width:8 3 in
    let st_bad_endpoint = of_int ~width:8 4 in
    let st_bad_length   = of_int ~width:8 5 in
    let st_bad_timeout  = of_int ~width:8 6 in
    let st_ok           = of_int ~width:8 0 in
    let status =
      mux2 c1 st_bad_magic
        (mux2 c2 st_bad_opcode
          (mux2 c3 st_bad_protocol
            (mux2 c4 st_bad_endpoint
              (mux2 c5 st_bad_length
                (mux2 c6 st_bad_timeout st_ok)))))
    in
    let pin_en = status ==:. 0 in
    let viol_len = pin_en &: ~: length_ok in
    let viol_timeout = pin_en &: ~: timeout_ok in
    let viol_proto = pin_en &: ~: proto_ok in
    let viol_endpoint = pin_en &: ~: endpoint_ok in
    let viol_code = status >:. 6 in
    { status; pin_en; viol_len; viol_timeout; viol_proto; viol_endpoint
    ; viol_code; ok_magic; valid_op; proto_ok; endpoint_ok; length_ok
    ; timeout_ok }
end

let w0 = input "w0" 32
let w1 = input "w1" 32
let w2 = input "w2" 32

module L = Logic (Signal)

let r = L.run w0 w1 w2

let status_out = output "status" r.status
let pin_en_out = output "pin_en" r.pin_en
let viol_len_out = output "viol_len" r.viol_len
let viol_timeout_out = output "viol_timeout" r.viol_timeout
let viol_proto_out = output "viol_proto" r.viol_proto
let viol_endpoint_out = output "viol_endpoint" r.viol_endpoint
let viol_code_out = output "viol_code" r.viol_code

let circuit =
  Circuit.create_exn ~name:"aegis_policy"
    [status_out; pin_en_out; viol_len_out; viol_timeout_out; viol_proto_out;
     viol_endpoint_out; viol_code_out]
