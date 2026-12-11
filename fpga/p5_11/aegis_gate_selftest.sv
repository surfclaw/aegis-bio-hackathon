// AEGIS-BIO P5.11: self-checking wrapper around aegis_gate for an FPGA with
// few pins (6 I/O instead of the 318 port bits of the bare gate).
//
// After reset a fixed script drives both channels with the same request
// words (accepted transfers, ping, rejected headers, result back-pressure,
// a bad-magic header followed by a crafted header, recovery, a request after
// recovery). Every gate output is folded into a 64-bit signature each cycle.
// At the end the signature and three event counters are compared with
// constants; pass_o or fail_o then stays high.
//
// The expected constants come from RTL simulation of this wrapper
// (tools/p5_11/ecp5_selftest.sh). The self-test therefore detects a change
// of behaviour against that simulation; it is not an independent reference.
//
// Not validated on a board. No pin locations are assigned.
module aegis_gate_selftest #(
  parameter logic [63:0] ExpSig    = 64'h0,
  parameter logic [23:0] ExpCounts = 24'h0   // {faults seen, results, grants}, 8 bits each
) (
  input  logic clk_i,
  input  logic rst_ni,
  output logic done_o,
  output logic pass_o,
  output logic fail_o,
  output logic alive_o      // toggles about every 2^23 clocks
);
  localparam int unsigned N = 78;
  typedef enum logic [1:0] {Word, Recover, Wait, ResReady} op_e;

  // {op, data}. The same word goes to both channels.
  function automatic logic [33:0] script(input logic [6:0] i);
    unique case (i)
      // UART transfer, 5 bytes (channel 1 must reject it: wrong opcode)
      0: script = {Word, 32'hA510_0000};  1: script = {Word, 32'h0001_0005};
      2: script = {Word, 32'h0000_0010};  3: script = {Word, 32'h4433_2211};
      4: script = {Word, 32'h0000_0055};
      // SPI transfer, 16 bytes, largest timeout (channel 0 must reject it)
      5: script = {Word, 32'hA531_1000};  6: script = {Word, 32'h0002_0010};
      7: script = {Word, 32'h000F_4240};  8: script = {Word, 32'h0302_0100};
      9: script = {Word, 32'h0706_0504}; 10: script = {Word, 32'h0B0A_0908};
      11: script = {Word, 32'h0F0E_0D0C};
      // ping
      12: script = {Word, 32'hA520_0000}; 13: script = {Word, 32'h0003_0000};
      14: script = {Word, 32'h0000_0000};
      // UART transfer with length 17: rejected, no payload follows
      15: script = {Word, 32'hA510_0000}; 16: script = {Word, 32'h0004_0011};
      17: script = {Word, 32'h0000_0000};
      // SPI transfer with timeout one above the limit: rejected, 1 payload word discarded
      18: script = {Word, 32'hA531_1000}; 19: script = {Word, 32'h0005_0004};
      20: script = {Word, 32'h000F_4241}; 21: script = {Word, 32'hDEAD_BEEF};
      22: script = {Wait, 32'h0};
      // result back-pressure: 7 pings while the host does not take results
      23: script = {ResReady, 32'h0};
      24: script = {Word, 32'hA520_0000}; 25: script = {Word, 32'h0010_0000}; 26: script = {Word, 32'h0};
      27: script = {Word, 32'hA520_0000}; 28: script = {Word, 32'h0011_0000}; 29: script = {Word, 32'h0};
      30: script = {Word, 32'hA520_0000}; 31: script = {Word, 32'h0012_0000}; 32: script = {Word, 32'h0};
      33: script = {Word, 32'hA520_0000}; 34: script = {Word, 32'h0013_0000}; 35: script = {Word, 32'h0};
      36: script = {Word, 32'hA520_0000}; 37: script = {Word, 32'h0014_0000}; 38: script = {Word, 32'h0};
      39: script = {Word, 32'hA520_0000}; 40: script = {Word, 32'h0015_0000}; 41: script = {Word, 32'h0};
      42: script = {Word, 32'hA520_0000}; 43: script = {Word, 32'h0016_0000}; 44: script = {Word, 32'h0};
      45: script = {Wait, 32'h0};
      46: script = {ResReady, 32'h3};
      47: script = {Wait, 32'h0};
      // bad magic, then words that would be valid transfers on each channel
      48: script = {Word, 32'h5A10_0000}; 49: script = {Word, 32'h0020_0004};
      50: script = {Word, 32'h0000_0001};
      51: script = {Word, 32'hA510_0000}; 52: script = {Word, 32'h0021_0004};
      53: script = {Word, 32'h0000_0001};
      54: script = {Word, 32'hA531_1000};
      55: script = {Wait, 32'h0};
      56: script = {Recover, 32'h0};
      57: script = {Wait, 32'h0};
      // after recovery both channels serve again
      58: script = {Word, 32'hA520_0000}; 59: script = {Word, 32'h0030_0000}; 60: script = {Word, 32'h0};
      61: script = {Word, 32'hA510_0000}; 62: script = {Word, 32'h0031_0001};
      63: script = {Word, 32'h0000_0002}; 64: script = {Word, 32'h0000_00AA};
      65: script = {Word, 32'hA531_1000}; 66: script = {Word, 32'h0032_0001};
      67: script = {Word, 32'h0000_0002}; 68: script = {Word, 32'h0000_00BB};
      // a result still waiting in the result FIFO must be dropped by recovery
      69: script = {ResReady, 32'h0};
      70: script = {Word, 32'hA520_0000}; 71: script = {Word, 32'h0040_0000}; 72: script = {Word, 32'h0};
      73: script = {Wait, 32'h0};
      74: script = {Recover, 32'h0};
      75: script = {Wait, 32'h0};
      76: script = {ResReady, 32'h3};
      77: script = {Wait, 32'h0};
      default: script = {Wait, 32'h0};
    endcase
  endfunction

  logic [1:0]       req_valid, req_ready, res_valid, res_ready, recover;
  logic [1:0]       grant, pay_valid, fault, integ_fault;
  logic [1:0][31:0] res_data, pay_data, grant_timeout;
  logic [1:0][15:0] grant_txn;
  logic [1:0][4:0]  grant_len;
  logic [31:0]      word;

  // The wrapper state uses the same external reset; the gate synchronises it itself.
  logic [1:0] rst_sync;
  logic       rst_n;
  always_ff @(posedge clk_i or negedge rst_ni)
    if (!rst_ni) rst_sync <= '0; else rst_sync <= {rst_sync[0], 1'b1};
  assign rst_n = rst_sync[1];

  aegis_gate u_gate (
    .clk_i, .rst_ni,
    .req_valid_i(req_valid), .req_ready_o(req_ready), .req_data_i({word, word}),
    .res_valid_o(res_valid), .res_ready_i(res_ready), .res_data_o(res_data),
    .recover_i(recover),
    .grant_o(grant), .grant_txn_o(grant_txn), .grant_len_o(grant_len),
    .grant_timeout_o(grant_timeout),
    .pay_valid_o(pay_valid), .pay_data_o(pay_data),
    .fault_o(fault), .integ_fault_o(integ_fault));

  logic [6:0]  idx;
  logic [1:0]  sent;        // channel already took the current word
  logic [7:0]  wait_cnt;
  logic [11:0] stall;
  logic        finished, timed_out;
  logic [33:0] cur;
  op_e         op;
  assign cur  = script(idx);
  assign op   = op_e'(cur[33:32]);
  assign word = cur[31:0];

  logic running, is_word, word_done;
  assign running   = rst_n & ~finished & (idx <= 7'(N));
  assign is_word   = running & (op == Word) & (idx != 7'(N));
  assign req_valid = {2{is_word}} & ~sent;
  assign recover   = {2{running & (op == Recover)}};
  assign word_done = &(sent | (req_valid & req_ready));

  logic [63:0] sig;
  logic [7:0]  n_grant, n_res, n_fault;
  logic [1:0]  fault_q;
  logic [63:0] fold;
  assign fold = {res_data[1], res_data[0]} ^ {pay_data[0], pay_data[1]}
              ^ {grant_timeout[1], grant_timeout[0]}
              ^ {grant_txn[0], grant_txn[1], 6'b0, grant_len[1], grant_len[0],
                 req_ready, res_valid, grant, pay_valid, fault, integ_fault, 4'b0};

  always_ff @(posedge clk_i or negedge rst_n) begin
    if (!rst_n) begin
      idx <= '0; sent <= '0; wait_cnt <= '0; stall <= '0; res_ready <= 2'b11;
      finished <= 1'b0; timed_out <= 1'b0;
      sig <= 64'h1; n_grant <= '0; n_res <= '0; n_fault <= '0; fault_q <= '0;
    end else if (!finished) begin
      // signature over every cycle of the run (x^64 + x^4 + x^3 + x + 1)
      sig     <= {sig[62:0], 1'b0} ^ (sig[63] ? 64'h1B : 64'h0) ^ fold;
      n_grant <= n_grant + 8'(grant[0]) + 8'(grant[1]);
      n_res   <= n_res + 8'(res_valid[0] & res_ready[0]) + 8'(res_valid[1] & res_ready[1]);
      fault_q <= fault;
      n_fault <= n_fault + 8'(fault[0] & ~fault_q[0]) + 8'(fault[1] & ~fault_q[1]);
      stall   <= stall + 12'd1;
      if (&stall) begin finished <= 1'b1; timed_out <= 1'b1; end
      if (idx == 7'(N)) begin
        // last wait, then stop
        wait_cnt <= wait_cnt + 8'd1;
        if (&wait_cnt) finished <= 1'b1;
      end else unique case (op)
        Word: begin
          sent <= sent | (req_valid & req_ready);
          if (word_done) begin sent <= '0; idx <= idx + 7'd1; stall <= '0; end
        end
        Recover: begin idx <= idx + 7'd1; stall <= '0; end
        ResReady: begin res_ready <= word[1:0]; idx <= idx + 7'd1; stall <= '0; end
        default: begin
          wait_cnt <= wait_cnt + 8'd1;
          if (wait_cnt[5:0] == 6'h3F) begin wait_cnt <= '0; idx <= idx + 7'd1; stall <= '0; end
        end
      endcase
    end
  end

  logic ok;
  assign ok     = ~timed_out & (sig == ExpSig) & ({n_fault, n_res, n_grant} == ExpCounts);
  assign done_o = finished;
  assign pass_o = finished & ok;
  assign fail_o = finished & ~ok;

  logic [23:0] beat;
  always_ff @(posedge clk_i or negedge rst_n)
    if (!rst_n) beat <= '0; else beat <= beat + 24'd1;
  assign alive_o = beat[23];
endmodule
