// Second version (after run r1): the r1 cover `a.rst_n && !rst_ni` was
// unreachable because reset assertion is asynchronous; it is now asserted as
// T1a, and the cover asks for a reset pulse after operation instead.
// P5.10 properties on the two-channel top aegis_gate, reset synchroniser
// included, production bank depths.
//  T1 reset contract: internal reset is asserted the cycle after rst_ni is
//     sampled low, and is released only after rst_ni was high for two samples.
//  T2 channel isolation (two-copy non-interference): copies A and B get the
//     same reset and the same channel-`Obs` inputs but unrelated inputs on the
//     other channel. Every output of channel `Obs` must be equal in A and B.
// rst_ni is held low for the first two cycles (both copies start from reset;
// bank memory contents stay unconstrained).
module top_props2 #(parameter int Obs = 0) (
  input logic              clk_i,
  input logic              rst_ni,
  input logic              o_req_valid, o_res_ready, o_recover,
  input logic [31:0]       o_req_data,
  input logic              xa_req_valid, xa_res_ready, xa_recover,
  input logic [31:0]       xa_req_data,
  input logic              xb_req_valid, xb_res_ready, xb_recover,
  input logic [31:0]       xb_req_data
);
  localparam int Oth = 1 - Obs;
  logic [1:0] a_rv, a_rr, a_rc, b_rv, b_rr, b_rc;
  logic [1:0][31:0] a_rd, b_rd;
  always_comb begin
    a_rv[Obs] = o_req_valid; a_rr[Obs] = o_res_ready; a_rc[Obs] = o_recover; a_rd[Obs] = o_req_data;
    b_rv[Obs] = o_req_valid; b_rr[Obs] = o_res_ready; b_rc[Obs] = o_recover; b_rd[Obs] = o_req_data;
    a_rv[Oth] = xa_req_valid; a_rr[Oth] = xa_res_ready; a_rc[Oth] = xa_recover; a_rd[Oth] = xa_req_data;
    b_rv[Oth] = xb_req_valid; b_rr[Oth] = xb_res_ready; b_rc[Oth] = xb_recover; b_rd[Oth] = xb_req_data;
  end

  logic [1:0] a_req_ready, a_res_valid, a_grant, a_pay_valid, a_fault, a_integ;
  logic [1:0] b_req_ready, b_res_valid, b_grant, b_pay_valid, b_fault, b_integ;
  logic [1:0][31:0] a_res_data, a_to, a_pay, b_res_data, b_to, b_pay;
  logic [1:0][15:0] a_txn, b_txn;
  logic [1:0][4:0]  a_len, b_len;

  aegis_gate a (.clk_i, .rst_ni, .req_valid_i(a_rv), .req_ready_o(a_req_ready), .req_data_i(a_rd),
    .res_valid_o(a_res_valid), .res_ready_i(a_rr), .res_data_o(a_res_data), .recover_i(a_rc),
    .grant_o(a_grant), .grant_txn_o(a_txn), .grant_len_o(a_len), .grant_timeout_o(a_to),
    .pay_valid_o(a_pay_valid), .pay_data_o(a_pay), .fault_o(a_fault), .integ_fault_o(a_integ));
  aegis_gate b (.clk_i, .rst_ni, .req_valid_i(b_rv), .req_ready_o(b_req_ready), .req_data_i(b_rd),
    .res_valid_o(b_res_valid), .res_ready_i(b_rr), .res_data_o(b_res_data), .recover_i(b_rc),
    .grant_o(b_grant), .grant_txn_o(b_txn), .grant_len_o(b_len), .grant_timeout_o(b_to),
    .pay_valid_o(b_pay_valid), .pay_data_o(b_pay), .fault_o(b_fault), .integ_fault_o(b_integ));

  logic [1:0] t = '0;
  logic       r1 = 1'b0, r2 = 1'b0;   // rst_ni sampled one and two cycles ago
  logic       seen_grant_o = 1'b0, seen_fault_o = 1'b0;
  always_ff @(posedge clk_i) begin
    if (t != 2'd3) t <= t + 2'd1;
    r1 <= rst_ni; r2 <= r1;
    if (t == 2'd3 && a_grant[Obs]) seen_grant_o <= 1'b1;
    if (t == 2'd3 && a_fault[Obs]) seen_fault_o <= 1'b1;
  end

  always_comb begin
    if (t < 2'd2) assume (!rst_ni);
    if (t >= 2'd2) begin
      // T1a asynchronous assertion: internal reset is low whenever rst_ni is low.
      if (!rst_ni) assert (!a.rst_n);
      // T1
      if (!r1) assert (!a.rst_n);
      if (a.rst_n) assert (r1 && r2);
      assert (a.rst_n == b.rst_n);
    end
    if (t == 2'd3) begin
      // T2
      assert (a_req_ready[Obs] == b_req_ready[Obs]);
      assert (a_res_valid[Obs] == b_res_valid[Obs]);
      if (a_res_valid[Obs]) assert (a_res_data[Obs] == b_res_data[Obs]);
      assert (a_grant[Obs] == b_grant[Obs]);
      if (a_grant[Obs]) begin
        assert (a_txn[Obs] == b_txn[Obs]);
        assert (a_len[Obs] == b_len[Obs]);
        assert (a_to[Obs] == b_to[Obs]);
      end
      assert (a_pay_valid[Obs] == b_pay_valid[Obs]);
      if (a_pay_valid[Obs]) assert (a_pay[Obs] == b_pay[Obs]);
      assert (a_fault[Obs] == b_fault[Obs]);
      assert (a_integ[Obs] == b_integ[Obs]);
    end
    // Reachability: the observed channel works while the other channel differs.
    cover (t == 2'd3 && a.rst_n);
    cover (t == 2'd3 && a_grant[Obs] && a_fault[Oth] && !b_fault[Oth]);
    cover (t == 2'd3 && a_fault[Obs] && a_grant[Oth] && !b_grant[Oth]);
    cover (t == 2'd3 && a_pay_valid[Obs] && a_rc[Oth] && !b_rc[Oth]);
    cover (t == 2'd3 && seen_grant_o && seen_fault_o && a_grant[Obs]);
    cover (t == 2'd3 && seen_grant_o && !rst_ni);
    cover (t == 2'd3 && seen_grant_o && rst_ni && !a.rst_n);
  end
endmodule
