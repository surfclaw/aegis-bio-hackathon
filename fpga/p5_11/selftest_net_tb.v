// Drives the synthesised wrapper until done_o; only the 6 pins are visible.
`timescale 1ns/1ps
module selftest_net_tb;
  reg clk = 0, rst_n = 0; wire done, pass, fail, alive;
  aegis_gate_selftest dut (.clk_i(clk), .rst_ni(rst_n), .done_o(done), .pass_o(pass), .fail_o(fail), .alive_o(alive));
  always #5 clk = ~clk;
  integer cyc = 0;
  always @(posedge clk) begin
    cyc = cyc + 1;
    if (cyc == 5) rst_n = 1;
    if (done || cyc > 200000) begin
      $display("SELFTEST cycles=%0d done=%b pass=%b fail=%b", cyc, done, pass, fail); $finish;
    end
  end
endmodule
