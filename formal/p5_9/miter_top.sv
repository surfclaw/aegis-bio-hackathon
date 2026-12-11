module miter_top (
  input clk_i, input rst_ni,
  input [1:0] req_valid_i, input [63:0] req_data_i,
  input [1:0] res_ready_i, input [1:0] recover_i
);
  wire [247:0] og, on;
  gold u_gold (.clk_i, .rst_ni, .req_valid_i, .req_data_i, .res_ready_i, .recover_i,
    .req_ready_o(og[1:0]), .res_valid_o(og[3:2]), .res_data_o(og[67:4]), .grant_o(og[69:68]),
    .grant_txn_o(og[101:70]), .grant_len_o(og[111:102]), .grant_timeout_o(og[175:112]),
    .pay_valid_o(og[177:176]), .pay_data_o(og[241:178]), .fault_o(og[243:242]),
    .integ_fault_o(og[245:244]));
  gate u_gate (.clk_i, .rst_ni, .req_valid_i, .req_data_i, .res_ready_i, .recover_i,
    .req_ready_o(on[1:0]), .res_valid_o(on[3:2]), .res_data_o(on[67:4]), .grant_o(on[69:68]),
    .grant_txn_o(on[101:70]), .grant_len_o(on[111:102]), .grant_timeout_o(on[175:112]),
    .pay_valid_o(on[177:176]), .pay_data_o(on[241:178]), .fault_o(on[243:242]),
    .integ_fault_o(on[245:244]));
  assign og[247:246] = 2'b0;
  assign on[247:246] = 2'b0;
  reg [2:0] t = 3'd0;        // saturating cycle count
  reg seen_grant = 1'b0, seen_fault = 1'b0;
  always @(posedge clk_i) begin
    if (t != 3'd7) t <= t + 3'd1;
    if (t == 3'd7 && |og[69:68]) seen_grant <= 1'b1;
    if (t == 3'd7 && |og[243:242]) seen_fault <= 1'b1;
  end
  always @(*) begin
    if (t < 3'd4) assume (!rst_ni);
    if (t == 3'd4 || t == 3'd5 || t == 3'd6) assume (rst_ni);  // release, let the synchroniser settle
    if (t == 3'd7) assert (og == on);
    cover (t == 3'd7 && seen_grant && seen_fault && rst_ni);
  end
endmodule
