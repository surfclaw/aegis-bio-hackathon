(* Differential-test executable for the Hardcaml AEGIS policy reference.
   Reads lines "w0 w1 w2" (hex, 32-bit) on stdin, prints "status pin_en"
   (decimal status, pin_en 0/1) per line using Hardcaml Cyclesim. *)

open Hardcaml

let find_port name ports =
  match List.find_opt (fun (n, _) -> n = name) ports with
  | Some (_, r) -> r
  | None -> failwith ("port not found: " ^ name)

let () =
  let sim = Cyclesim.create Aegis_policy.circuit in
  let in_ports = Cyclesim.in_ports sim in
  let out_ports = Cyclesim.out_ports sim in
  let w0 = find_port "w0" in_ports in
  let w1 = find_port "w1" in_ports in
  let w2 = find_port "w2" in_ports in
  let status = find_port "status" out_ports in
  let pin_en = find_port "pin_en" out_ports in
  (try
     while true do
       let line = input_line stdin in
       match String.split_on_char ' ' line with
       | [a; b; c] ->
           let v0 = int_of_string a and v1 = int_of_string b and v2 = int_of_string c in
           w0 := Bits.of_int ~width:32 v0;
           w1 := Bits.of_int ~width:32 v1;
           w2 := Bits.of_int ~width:32 v2;
           Cyclesim.cycle sim;
           Printf.printf "%d %d\n" (Bits.to_int !status) (Bits.to_int !pin_en);
           flush stdout
       | _ -> ()
     done
   with End_of_file -> ())
