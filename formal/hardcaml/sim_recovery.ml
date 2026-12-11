(* Cyclesim driver for the P5.6 recovery reference. One stdin line per
   cycle: "recover word_valid word res_ready" (decimal/0x). Prints the
   combinational outputs seen in that cycle before the clock edge:
   "word_ready status_valid status_word start fault". *)
open Hardcaml

let () =
  let v = if Array.length Sys.argv > 1 then Sys.argv.(1) else "good" in
  let sim =
    Cyclesim.create (Aegis_recovery.create (Aegis_recovery.mutant_of_string v))
  in
  (* A variant that ignores an input has no such port; drive a dummy. *)
  let i n = (try Cyclesim.in_port sim n with _ -> ref (Bits.zero 1)) and o n = Cyclesim.out_port ~clock_edge:Before sim n in
  let clear = i "clear" and recover = i "recover" and wv = i "word_valid" in
  let word = i "word" and rr = i "res_ready" in
  let outs = List.map o [ "word_ready"; "status_valid"; "status_word"; "start"; "fault" ] in
  clear := Bits.vdd; Cyclesim.cycle sim; clear := Bits.gnd;
  try
    while true do
      match String.split_on_char ' ' (input_line stdin) with
      | [ a; b; c; d ] ->
          recover := Bits.of_int ~width:1 (int_of_string a);
          wv := Bits.of_int ~width:1 (int_of_string b);
          word := Bits.of_int ~width:32 (int_of_string c);
          rr := Bits.of_int ~width:1 (int_of_string d);
          Cyclesim.cycle sim;
          print_endline
            (String.concat " " (List.map (fun r -> string_of_int (Bits.to_int !r)) outs))
      | _ -> ()
    done
  with End_of_file -> ()
