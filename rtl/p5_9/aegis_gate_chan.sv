// AEGIS-BIO hardware request gate, one channel (P5.9 candidate).
//
// Request bank -> fail-closed front-end -> result bank, as hardware.
// The front-end is the Hardcaml-emitted aegis_recovery_{uart,spi} circuit
// (formal/hardcaml/aegis_recovery.ml); both banks are Pavona prim_fifo_sync
// with duplicated pointers (Secure = 1).
//
// recover_i is the whole host recovery of the firmware contract in one
// cycle: front-end back to header word 0 and both banks cleared.
// A pointer-integrity error of either bank latches integ_fault_o, which
// stops pops, grants and results until recover_i.
//
// This gates requests only. It drives no UART/SPI pins and contains no
// transfer engine; grant_o and the payload stream feed one.
module aegis_gate_chan #(
  parameter bit          Spi      = 1'b0,
  parameter int unsigned ReqDepth = 8,
  parameter int unsigned ResDepth = 4
) (
  input  logic        clk_i,
  input  logic        rst_ni,       // synchronous to clk_i
  // host request bank
  input  logic        req_valid_i,
  output logic        req_ready_o,
  input  logic [31:0] req_data_i,
  // host result bank
  output logic        res_valid_o,
  input  logic        res_ready_i,
  output logic [31:0] res_data_o,
  // host recovery
  input  logic        recover_i,
  // transfer engine side
  output logic        grant_o,      // one cycle: request accepted
  output logic [15:0] grant_txn_o,
  output logic [4:0]  grant_len_o,
  output logic [31:0] grant_timeout_o,
  output logic        pay_valid_o,  // payload word of the accepted request
  output logic [31:0] pay_data_o,
  // state
  output logic        fault_o,      // untrusted header seen; waits for recover_i
  output logic        integ_fault_o // bank pointer integrity error; waits for recover_i
);

  logic        word_valid, word_ready, req_rvalid, req_rready, req_err;
  logic [31:0] word;
  logic        status_valid, start, core_res_ready, res_wready, res_err;
  logic [31:0] status_word, hdr_w0, hdr_w1, hdr_w2;
  logic [7:0]  status;
  logic [2:0]  state;
  logic        integ_fault_q;

  prim_fifo_sync #(
    .Width(32), .Pass(1'b0), .Depth(ReqDepth), .Secure(1'b1)
  ) u_req (
    .clk_i, .rst_ni,
    .clr_i   (recover_i),
    .wvalid_i(req_valid_i),
    .wready_o(req_ready_o),
    .wdata_i (req_data_i),
    .rvalid_o(req_rvalid),
    .rready_i(req_rready),
    .rdata_o (word),
    .full_o  (),
    .depth_o (),
    .err_o   (req_err)
  );

  assign word_valid     = req_rvalid & ~integ_fault_q;
  assign req_rready     = word_ready & ~integ_fault_q;
  assign core_res_ready = res_wready & ~integ_fault_q;

  if (Spi) begin : g_spi
    aegis_recovery_spi u_core (
      .clock(clk_i), .clear(~rst_ni), .recover(recover_i),
      .word_valid(word_valid), .word(word), .res_ready(core_res_ready),
      .word_ready(word_ready), .status_valid(status_valid), .status(status),
      .status_word(status_word), .start(start), .fault(fault_o), .state(state),
      .hdr_w0(hdr_w0), .hdr_w1(hdr_w1), .hdr_w2(hdr_w2));
  end else begin : g_uart
    aegis_recovery_uart u_core (
      .clock(clk_i), .clear(~rst_ni), .recover(recover_i),
      .word_valid(word_valid), .word(word), .res_ready(core_res_ready),
      .word_ready(word_ready), .status_valid(status_valid), .status(status),
      .status_word(status_word), .start(start), .fault(fault_o), .state(state),
      .hdr_w0(hdr_w0), .hdr_w1(hdr_w1), .hdr_w2(hdr_w2));
  end

  prim_fifo_sync #(
    .Width(32), .Pass(1'b0), .Depth(ResDepth), .Secure(1'b1)
  ) u_res (
    .clk_i, .rst_ni,
    .clr_i   (recover_i),
    .wvalid_i(status_valid & ~recover_i),
    .wready_o(res_wready),
    .wdata_i (status_word),
    .rvalid_o(res_valid_o),
    .rready_i(res_ready_i),
    .rdata_o (res_data_o),
    .full_o  (),
    .depth_o (),
    .err_o   (res_err)
  );

  always_ff @(posedge clk_i) begin
    if (!rst_ni || recover_i) integ_fault_q <= 1'b0;
    else if (req_err || res_err) integ_fault_q <= 1'b1;
  end
  assign integ_fault_o = integ_fault_q;

  assign grant_o         = start & ~recover_i;
  assign grant_txn_o     = hdr_w1[31:16];
  assign grant_len_o     = hdr_w1[4:0];
  assign grant_timeout_o = hdr_w2;
  // The front-end also pops the payload of a rejected request (to discard
  // it); only the payload of the last granted request is forwarded.
  logic granted_q;
  always_ff @(posedge clk_i) begin
    if (!rst_ni || recover_i) granted_q <= 1'b0;
    else if (status_valid) granted_q <= start;
  end
  assign pay_valid_o     = word_valid & word_ready & (state == 3'd4) & granted_q & ~recover_i;
  assign pay_data_o      = word;

  logic unused;
  assign unused = ^{status, hdr_w0, hdr_w1[15:5]};

endmodule
