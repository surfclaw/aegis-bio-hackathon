// P5.9 properties for one channel of the hardware gate (aegis_gate_chan),
// with small banks (request 4, result 2) so that full/empty corners are
// reachable at small depth. Checked with SymbiYosys; see README.md.
// The policy decision is compared with the hand-written rtl-ref/policy_fsm.v.
// Scope: this RTL only. Not the BIO RTL, not the firmware binary.
module gate_props #(parameter bit Spi = 1'b0) (
  input logic        clk_i,
  input logic        rst_ni,
  input logic        req_valid_i,
  input logic [31:0] req_data_i,
  input logic        res_ready_i,
  input logic        recover_i
);
  logic        req_ready, res_valid, grant, pay_valid, fault, integ;
  logic [31:0] res_data, grant_timeout, pay_data;
  logic [15:0] grant_txn;
  logic [4:0]  grant_len;

  aegis_gate_chan #(.Spi(Spi), .ReqDepth(4), .ResDepth(2)) dut (
    .clk_i, .rst_ni, .req_valid_i, .req_ready_o(req_ready), .req_data_i,
    .res_valid_o(res_valid), .res_ready_i, .res_data_o(res_data), .recover_i,
    .grant_o(grant), .grant_txn_o(grant_txn), .grant_len_o(grant_len),
    .grant_timeout_o(grant_timeout), .pay_valid_o(pay_valid), .pay_data_o(pay_data),
    .fault_o(fault), .integ_fault_o(integ));

  logic [7:0] ref_status;
  logic       ref_pin_en;
  policy_fsm u_ref (.w0(dut.hdr_w0), .w1(dut.hdr_w1), .w2(dut.hdr_w2),
                    .status(ref_status), .pin_en(ref_pin_en),
                    .viol_len(), .viol_timeout(), .viol_proto(), .viol_endpoint(), .viol_code());
  logic [3:0] opcode;
  assign opcode = dut.hdr_w0[23:20];
  logic own_op;
  assign own_op = opcode == (Spi ? 4'd3 : 4'd1) || opcode == 4'd2;

  logic       init = 1'b1;
  logic       past_clear = 1'b0;   // reset or recovery in the previous cycle
  logic       past_fault = 1'b0;
  logic       ghost_fault = 1'b0;  // bad-magic result written, no recovery since
  logic [2:0] res_pending = '0;    // result words written since recovery, not yet read
  logic [2:0] pay_left = '0;       // payload words still owed to the engine
  logic       seen_fault = 1'b0, seen_recovered = 1'b0;
  logic       clear;
  assign clear = !rst_ni || recover_i;
  logic res_wr, res_rd;
  assign res_wr = dut.status_valid && dut.res_wready && !recover_i;
  assign res_rd = res_valid && res_ready_i;

  always_ff @(posedge clk_i) begin
    init <= 1'b0;
    past_clear <= clear;
    past_fault <= ghost_fault && !clear;
    if (clear) ghost_fault <= 1'b0;
    else if (res_wr && dut.status == 8'd1) ghost_fault <= 1'b1;
    if (clear) res_pending <= '0;
    else res_pending <= res_pending + 3'(res_wr) - 3'(res_rd);
    if (clear) pay_left <= '0;
    else if (grant) pay_left <= opcode == 4'd2 ? 3'd0 : 3'((grant_len + 5'd3) >> 2);
    else if (pay_valid) pay_left <= pay_left - 3'd1;
    if (ghost_fault) seen_fault <= 1'b1;
    if (seen_fault && past_clear) seen_recovered <= 1'b1;
  end

  always_comb begin
    if (init) assume (!rst_ni);
    if (!init && rst_ni) begin
`ifndef A_POLICY_ONLY
      // G1 fail-closed latch: nothing is popped, granted, forwarded or reported.
      if (ghost_fault) begin
        assert (!dut.req_rready);
        assert (!grant);
        assert (!pay_valid);
        assert (!dut.status_valid);
      end
      // G2 the latch holds until reset or recovery.
      if (past_fault) assert (ghost_fault);
      assert (ghost_fault == fault);
`endif
`ifndef A_CONTROL_ONLY
      // G3 a grant is a policy-accepted header of this channel's own opcode.
      if (grant) begin
        assert (ref_pin_en);
        assert (ref_status == 8'd0);
        assert (own_op);
      end
      if (dut.status_valid) begin
        assert (dut.status == (ref_status != 8'd1 && !own_op ? 8'd2 : ref_status));
        assert (dut.status_word == {dut.hdr_w1[31:16], dut.status, 8'd0});
      end
`endif
`ifndef A_POLICY_ONLY
      if (grant) assert (!fault && !integ);
      // G4 the cycle after reset/recovery: both banks empty, latches clear.
      if (past_clear) begin
        assert (!res_valid);
        assert (!dut.req_rvalid);
        assert (!fault);
        assert (!integ);
        assert (dut.state == 3'd0);
        assert (!grant);
        assert (!pay_valid);
      end
      // G5 no stale completion: every result word on offer was written
      // after the last recovery.
      assert (res_valid == (res_pending != 3'd0));
      assert (res_pending <= 3'd2);
      // G6 only payload of the granted request reaches the engine.
      if (pay_valid) assert (pay_left != 3'd0);
      assert (pay_left <= 3'd4);
      // G7 bank pointer integrity never trips without fault injection.
      assert (!integ);
      assert (!dut.req_err && !dut.res_err);
      // G8 progress: a decided header is reported as soon as the result bank has room.
      if (dut.state == 3'd3 && dut.res_wready) assert (dut.status_valid);
      assert (dut.state <= 3'd5);
`endif
    end
    // Reachability (non-vacuity).
    cover (!init && rst_ni && ghost_fault);
    cover (!init && rst_ni && grant);
    cover (!init && rst_ni && pay_valid && pay_left == 3'd1);
    cover (!init && rst_ni && seen_recovered && grant);
    cover (!init && rst_ni && seen_recovered && ghost_fault);
    cover (!init && rst_ni && !req_ready);
    cover (!init && rst_ni && dut.state == 3'd3 && !dut.res_wready);
    cover (!init && rst_ni && res_pending == 3'd2 && recover_i);
    cover (!init && rst_ni && dut.status_valid && dut.status == 8'd2 && !own_op && ref_status == 8'd0);
  end
endmodule
