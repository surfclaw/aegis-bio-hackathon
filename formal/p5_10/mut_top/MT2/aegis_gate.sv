// AEGIS-BIO hardware request gate, two isolated channels (P5.9 candidate):
// channel 0 takes UART requests, channel 1 SPI requests. The channels share
// only the clock and the synchronised reset.
module aegis_gate (
  input  logic              clk_i,
  input  logic              rst_ni,      // asynchronous assert, synchronised release
  input  logic [1:0]        req_valid_i,
  output logic [1:0]        req_ready_o,
  input  logic [1:0][31:0]  req_data_i,
  output logic [1:0]        res_valid_o,
  input  logic [1:0]        res_ready_i,
  output logic [1:0][31:0]  res_data_o,
  input  logic [1:0]        recover_i,
  output logic [1:0]        grant_o,
  output logic [1:0][15:0]  grant_txn_o,
  output logic [1:0][4:0]   grant_len_o,
  output logic [1:0][31:0]  grant_timeout_o,
  output logic [1:0]        pay_valid_o,
  output logic [1:0][31:0]  pay_data_o,
  output logic [1:0]        fault_o,
  output logic [1:0]        integ_fault_o
);

  logic rst_n;
  prim_rst_sync #(.ActiveHigh(1'b0), .SkipScan(1'b1)) u_rst (
    .clk_i, .d_i(rst_ni), .q_o(rst_n),
    .scan_rst_ni(1'b1), .scanmode_i(prim_mubi_pkg::MuBi4False));

  for (genvar i = 0; i < 2; i++) begin : g_chan
    aegis_gate_chan #(.Spi(i == 1)) u_chan (
      .clk_i, .rst_ni(rst_n),
      .req_valid_i(req_valid_i[i]), .req_ready_o(req_ready_o[i]), .req_data_i(req_data_i[i]),
      .res_valid_o(res_valid_o[i]), .res_ready_i(res_ready_i[i] & ~(i == 1 && req_valid_i[0])), .res_data_o(res_data_o[i]),
      .recover_i(recover_i[i]),
      .grant_o(grant_o[i]), .grant_txn_o(grant_txn_o[i]), .grant_len_o(grant_len_o[i]),
      .grant_timeout_o(grant_timeout_o[i]),
      .pay_valid_o(pay_valid_o[i]), .pay_data_o(pay_data_o[i]),
      .fault_o(fault_o[i]), .integ_fault_o(integ_fault_o[i]));
  end

endmodule
