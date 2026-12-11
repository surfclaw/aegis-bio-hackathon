// P5.6 bounded/inductive checks for the Hardcaml-emitted recovery reference
// (rtl-ref/p5_6/aegis_recovery*.v). The ghost latch below is derived only
// from the DUT's externally visible status stream, and the policy decision
// is compared with the hand-written rtl-ref/policy_fsm.v. Reference model
// only: this is not the BIO RTL and not the firmware binary.
// Defines: CONTROL_ONLY drops A3; A3_ONLY keeps only A3. A3 is combinational
// in the header registers, so 1-step induction from an arbitrary state
// proves it for every state; the control assertions are then proved by
// k-induction without it.
module recovery_props (
    input clock, input clear, input recover, input word_valid,
    input [31:0] word, input res_ready
);
    wire word_ready, status_valid, start, fault;
    wire [7:0] status;
    wire [31:0] status_word, hdr_w0, hdr_w1, hdr_w2;
    wire [2:0] state;
    aegis_recovery dut (
        .clock(clock), .clear(clear),
`ifndef NO_RECOVER_PORT
        .recover(recover),   // Hardcaml drops the port in the recover_ignored variant
`endif
        .word_valid(word_valid),
        .word(word), .res_ready(res_ready), .word_ready(word_ready),
        .status_valid(status_valid), .status(status), .status_word(status_word),
        .start(start), .fault(fault), .state(state),
        .hdr_w0(hdr_w0), .hdr_w1(hdr_w1), .hdr_w2(hdr_w2));

    wire [7:0] ref_status; wire ref_pin_en;
    policy_fsm ref (.w0(hdr_w0), .w1(hdr_w1), .w2(hdr_w2),
                    .status(ref_status), .pin_en(ref_pin_en));

    reg init = 1'b1;
    reg ghost_fault = 1'b0;      // bad-magic status seen, no recover since
    reg past_recover = 1'b0;
    reg past_fault = 1'b0;
    reg seen_fault = 1'b0, seen_recovered = 1'b0;
    always @(posedge clock) begin
        init <= 1'b0;
        past_recover <= recover | clear;
        past_fault <= ghost_fault & ~recover & ~clear;
        if (clear | recover) ghost_fault <= 1'b0;
        else if (status_valid && status == 8'd1) ghost_fault <= 1'b1;
        if (ghost_fault) seen_fault <= 1'b1;
        if (seen_fault && past_recover) seen_recovered <= 1'b1;
    end

`ifdef FORMAL
    always @(*) begin
        if (init) assume (clear);
        if (!init) begin
`ifndef A3_ONLY
            // A1 latch: after a bad-magic status the bank is never popped,
            //    nothing starts and nothing more is reported.
            if (ghost_fault) begin
                assert (!word_ready);
                assert (!start);
                assert (!status_valid);
            end
            // A2 latch persists until recover/clear.
            if (past_fault) assert (ghost_fault);
`endif
            // A3 decision equals the independent policy RTL.
`ifndef CONTROL_ONLY
            if (status_valid) begin
                assert (status == ref_status);
                assert (start == ref_pin_en);
                assert (status_word == {hdr_w1[31:16], ref_status, 8'd0});
            end
`endif
`ifndef A3_ONLY
            // A4 recovery returns to header-word-0 with the latch clear.
            if (past_recover) begin
                assert (state == 3'd0);
                assert (word_ready);
                assert (!fault);
            end
            // A5 no pop while a status is pending (result bank backpressure).
            if (state == 3'd3) assert (!word_ready);
            // Inductive strengthening.
            assert (ghost_fault == fault);
            assert (state <= 3'd5);
`endif
        end
        // Reachability (non-vacuity).
        cover (!init && ghost_fault);
        cover (!init && start);
        cover (!init && seen_recovered && start);
        cover (!init && state == 3'd4);
        cover (!init && state == 3'd3 && !res_ready);
        cover (!init && seen_recovered && ghost_fault);
    end
`endif
endmodule
