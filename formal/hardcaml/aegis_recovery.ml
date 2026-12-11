(* AEGIS-BIO P5.6 fail-closed request front-end, Hardcaml REFERENCE model.
   Word-serial view of one worker's request bank:
     word_valid/word/word_ready : request bank pop handshake
     res_ready                  : result bank can take the status word
     recover                    : host restart + bank clear (synchronous)
   States: 0 H0, 1 H1, 2 H2 (header words), 3 DEC (status pending),
           4 PAY (consume trusted payload), 5 FAULT (latched).
   A bad-magic header reports once from DEC and enters FAULT; FAULT never
   asserts word_ready. This models request framing only: no pins, timing,
   payload data or BIO hardware. [mutant] selects a deliberately broken
   variant used as a negative control. *)

open Hardcaml
open Signal

type mutant = Good | No_latch | Fault_ready | Recover_ignored | Dec_ready

(* [worker] (P5.9): when given, only that transfer opcode (1 UART, 3 SPI)
   and PING pass rule 2, as the per-worker firmware does. Without it the
   emitted circuit is the unchanged P5.6 reference. *)
let create ?worker mutant =
  let clock = input "clock" 1 in
  let clear = input "clear" 1 in
  let recover = input "recover" 1 in
  let word_valid = input "word_valid" 1 in
  let word = input "word" 32 in
  let res_ready = input "res_ready" 1 in
  let spec = Reg_spec.create ~clock ~clear () in
  let st n = of_int ~width:3 n in
  let state = wire 3 and w0 = wire 32 and w1 = wire 32 and w2 = wire 32 in
  let cnt = wire 3 in
  let is n = state ==: st n in
  let word_ready =
    is 0 |: is 1 |: is 2 |: is 4
    |: (if mutant = Fault_ready then is 5 else gnd)
    |: (if mutant = Dec_ready then is 3 else gnd)
  in
  let take = word_valid &: word_ready in
  let opcode = select w0 23 20 and length = select w1 15 0 in
  let ok_magic = select w0 31 24 ==:. 0xA5 in
  let proto = select w0 19 16 and endpoint = select w0 15 12 in
  let xfer = (opcode ==:. 1) |: (opcode ==:. 3) in
  let ping = opcode ==:. 2 in
  let code n = of_int ~width:8 n in
  let allowed =
    match worker with None -> xfer |: ping | Some op -> (opcode ==:. op) |: ping
  in
  let name =
    match worker with
    | None -> "aegis_recovery" | Some 1 -> "aegis_recovery_uart"
    | Some _ -> "aegis_recovery_spi"
  in
  (* Same rule order as spec policy_rules; written out here because the
     frozen v1.1 module exposes only a whole circuit. Checked against the
     hand-written rtl-ref/policy_fsm.v by the formal wrapper. *)
  let p =
    mux2 (~:ok_magic) (code 1)
      (mux2 (~:allowed) (code 2)
         (mux2 (((opcode ==:. 1) &: (proto <>:. 0)) |: ((opcode ==:. 3) &: (proto <>:. 1))) (code 3)
            (mux2 (((opcode ==:. 1) &: (endpoint <>:. 0)) |: ((opcode ==:. 3) &: (endpoint <>:. 1))
                   |: (ping &: (endpoint <>:. 0))) (code 4)
               (mux2 ((xfer &: ((length ==:. 0) |: (length >:. 16))) |: (ping &: (length <>:. 0))) (code 5)
                  (mux2 (w2 >:. 1_000_000) (code 6) (code 0))))))
  in
  let npay =
    mux2 (ok_magic &: xfer &: (length <>:. 0) &: (length <=:. 16))
      (uresize (srl (uresize length 5 +:. 3) 2) 3)
      (zero 3)
  in
  let status_valid = is 3 &: res_ready in
  let after_dec =
    mux2 (~:ok_magic)
      (if mutant = No_latch then st 0 else st 5)
      (mux2 (npay ==:. 0) (st 0) (st 4))
  in
  let next =
    mux state
      [ mux2 take (st 1) (st 0);
        mux2 take (st 2) (st 1);
        mux2 take (st 3) (st 2);
        mux2 res_ready after_dec (st 3);
        mux2 (take &: (cnt ==:. 1)) (st 0) (st 4);
        st 5; st 0; st 0 ]
  in
  let rec_eff = if mutant = Recover_ignored then gnd else recover in
  state <== reg spec (mux2 rec_eff (st 0) next);
  w0 <== reg spec ~enable:(take &: is 0) word;
  w1 <== reg spec ~enable:(take &: is 1) word;
  w2 <== reg spec ~enable:(take &: is 2) word;
  cnt <== reg spec
            (mux2 status_valid npay (mux2 (take &: is 4) (cnt -:. 1) cnt));
  let status_word = select w1 31 16 @: p @: zero 8 in
  Circuit.create_exn ~name
    [ output "word_ready" word_ready;
      output "status_valid" status_valid;
      output "status" p;
      output "status_word" status_word;
      output "start" (status_valid &: (p ==:. 0));
      output "fault" (is 5);
      output "state" state;
      output "hdr_w0" w0; output "hdr_w1" w1; output "hdr_w2" w2 ]

let mutant_of_string = function
  | "good" -> Good | "no_latch" -> No_latch | "fault_ready" -> Fault_ready
  | "recover_ignored" -> Recover_ignored | "dec_ready" -> Dec_ready
  | s -> failwith ("unknown variant: " ^ s)
