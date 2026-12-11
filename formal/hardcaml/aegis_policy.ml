(* AEGIS-BIO spec v1.1.0 policy reference FSM in Hardcaml.
   Combinational policy decision over the 3-word transaction header.
   Mirrors spec/transaction_spec.json policy_rules and the firmware policy
   chain in sw/aegis_spi/main.c / sw/aegis_uart/main.c.
   This is a REFERENCE model: it does not model pins, timing or the BIO
   hardware. Status codes match the spec exactly. *)

open Hardcaml
open Signal

let w0 = input "w0" 32
let w1 = input "w1" 32
let w2 = input "w2" 32

let magic_b  = select w0 31 24
let opcode   = select w0 23 20
let proto    = select w0 19 16
let endpoint = select w0 15 12
let length   = select w1 15 0
let timeout_q = w2

let ok_magic   = magic_b ==:. 0xA5
let valid_op   = (opcode ==:. 1) |: (opcode ==:. 2) |: (opcode ==:. 3)
let proto_ok   =
  ((opcode ==:. 1) &: (proto ==:. 0))
  |: ((opcode ==:. 3) &: (proto ==:. 1))
  |: (opcode ==:. 2)
let endpoint_ok =
  ((opcode ==:. 1) &: (endpoint ==:. 0))
  |: ((opcode ==:. 3) &: (endpoint ==:. 1))
  |: ((opcode ==:. 2) &: (endpoint ==:. 0))
let length_ok =
  ((((opcode ==:. 1) |: (opcode ==:. 3)) &: (length <>:. 0) &: (length <=:. 16))
  |: ((opcode ==:. 2) &: (length ==:. 0)))
let timeout_ok = timeout_q <=:. 1_000_000

let c1 = ~: ok_magic
let c2 = ok_magic &: ~: valid_op
let c3 = ok_magic &: valid_op &: ~: proto_ok
let c4 = ok_magic &: valid_op &: proto_ok &: ~: endpoint_ok
let c5 = ok_magic &: valid_op &: proto_ok &: endpoint_ok &: ~: length_ok
let c6 = ok_magic &: valid_op &: proto_ok &: endpoint_ok &: length_ok &: ~: timeout_ok

let st_bad_magic    = of_int ~width:8 1
let st_bad_opcode   = of_int ~width:8 2
let st_bad_protocol = of_int ~width:8 3
let st_bad_endpoint = of_int ~width:8 4
let st_bad_length   = of_int ~width:8 5
let st_bad_timeout  = of_int ~width:8 6
let st_ok           = of_int ~width:8 0

let status =
  mux2 c1 st_bad_magic
    (mux2 c2 st_bad_opcode
      (mux2 c3 st_bad_protocol
        (mux2 c4 st_bad_endpoint
          (mux2 c5 st_bad_length
            (mux2 c6 st_bad_timeout st_ok)))))

let pin_en = status ==:. 0

(* Violation flags (1 = safety property broken); same contract as
   rtl-ref/policy_fsm.v so the same yosys bounded proofs apply. *)
let viol_len = pin_en &: ~: length_ok
let viol_timeout = pin_en &: ~: timeout_ok
let viol_proto = pin_en &: ~: proto_ok
let viol_endpoint = pin_en &: ~: endpoint_ok
let viol_code = status >:. 6

let status_out = output "status" status
let pin_en_out = output "pin_en" pin_en
let viol_len_out = output "viol_len" viol_len
let viol_timeout_out = output "viol_timeout" viol_timeout
let viol_proto_out = output "viol_proto" viol_proto
let viol_endpoint_out = output "viol_endpoint" viol_endpoint
let viol_code_out = output "viol_code" viol_code

let circuit =
  Circuit.create_exn ~name:"aegis_policy"
    [status_out; pin_en_out; viol_len_out; viol_timeout_out; viol_proto_out;
     viol_endpoint_out; viol_code_out]
