`timescale 1ns / 1ps

module tb_aegis_policy_axil;
    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg resetn = 1'b0;
    reg [31:0] awaddr = 32'b0;
    reg awvalid = 1'b0;
    wire awready;
    reg [31:0] wdata = 32'b0;
    reg [3:0] wstrb = 4'b0;
    reg wvalid = 1'b0;
    wire wready;
    wire [1:0] bresp;
    wire bvalid;
    reg bready = 1'b0;
    reg [31:0] araddr = 32'b0;
    reg arvalid = 1'b0;
    wire arready;
    wire [31:0] rdata;
    wire [1:0] rresp;
    wire rvalid;
    reg rready = 1'b0;
    wire command_valid;
    wire [31:0] command_w0;
    wire [31:0] command_w1;
    wire [31:0] command_w2;
    wire [7:0] last_status;
    wire last_accept;
    integer fd;
    integer scan_rc;
    integer count = 0;
    integer command_pulses = 0;
    integer pulses_before;
    reg [31:0] vec_w0;
    reg [31:0] vec_w1;
    reg [31:0] vec_w2;
    reg [31:0] expected_status;
    reg [31:0] expected_pin;
    reg [31:0] readback;

    aegis_policy_axil dut (
        .s_axi_aclk(clk),
        .s_axi_aresetn(resetn),
        .s_axi_awaddr(awaddr),
        .s_axi_awvalid(awvalid),
        .s_axi_awready(awready),
        .s_axi_wdata(wdata),
        .s_axi_wstrb(wstrb),
        .s_axi_wvalid(wvalid),
        .s_axi_wready(wready),
        .s_axi_bresp(bresp),
        .s_axi_bvalid(bvalid),
        .s_axi_bready(bready),
        .s_axi_araddr(araddr),
        .s_axi_arvalid(arvalid),
        .s_axi_arready(arready),
        .s_axi_rdata(rdata),
        .s_axi_rresp(rresp),
        .s_axi_rvalid(rvalid),
        .s_axi_rready(rready),
        .command_valid(command_valid),
        .command_w0(command_w0),
        .command_w1(command_w1),
        .command_w2(command_w2),
        .last_status(last_status),
        .last_accept(last_accept)
    );

    always @(posedge clk)
        if (command_valid) command_pulses <= command_pulses + 1;

    initial begin
        #100000000;
        $fatal(1, "AXI-Lite testbench watchdog expired");
    end

    task axi_write;
        input [31:0] address;
        input [31:0] data;
        begin
            @(negedge clk);
            awaddr = address;
            awvalid = 1'b1;
            @(posedge clk);
            while (!awready) @(posedge clk);
            @(negedge clk);
            awvalid = 1'b0;

            @(negedge clk);
            wdata = data;
            wstrb = 4'hF;
            wvalid = 1'b1;
            @(posedge clk);
            while (!wready) @(posedge clk);
            @(negedge clk);
            wvalid = 1'b0;

            while (!bvalid) @(posedge clk);
            @(negedge clk);
            bready = 1'b1;
            @(posedge clk);
            @(negedge clk);
            bready = 1'b0;
            if (bresp != 2'b00) $fatal(1, "unexpected AXI write response");
        end
    endtask

    task axi_read;
        input [31:0] address;
        output [31:0] data;
        begin
            @(negedge clk);
            araddr = address;
            arvalid = 1'b1;
            @(posedge clk);
            while (!arready) @(posedge clk);
            @(negedge clk);
            arvalid = 1'b0;
            while (!rvalid) @(posedge clk);
            data = rdata;
            if (rresp != 2'b00) $fatal(1, "unexpected AXI read response");
            @(negedge clk);
            rready = 1'b1;
            @(posedge clk);
            @(negedge clk);
            rready = 1'b0;
        end
    endtask

    initial begin
        repeat (3) @(posedge clk);
        @(negedge clk);
        resetn = 1'b1;
        fd = $fopen("evidence/p5_3/p6/vectors.txt", "r");
        if (fd == 0) $fatal(1, "cannot open vectors.txt");

        while (!$feof(fd)) begin
            scan_rc = $fscanf(fd, "%h %h %h %h %h\n",
                              vec_w0, vec_w1, vec_w2,
                              expected_status, expected_pin);
            if (scan_rc == 5) begin
                axi_write(32'h00, vec_w0);
                axi_write(32'h04, vec_w1);
                axi_write(32'h08, vec_w2);
                pulses_before = command_pulses;
                axi_write(32'h0C, 32'h1);
                if (command_pulses != pulses_before + 1)
                    $fatal(1, "missing command pulse at vector %0d", count);
                if (command_w0 !== vec_w0 ||
                    command_w1 !== vec_w1 ||
                    command_w2 !== vec_w2)
                    $fatal(1, "command snapshot mismatch at vector %0d", count);
                if (last_status !== expected_status[7:0] ||
                    last_accept !== expected_pin[0])
                    $fatal(1, "latched result mismatch at vector %0d", count);
                axi_read(32'h10, readback);
                if (readback[7:0] !== expected_status[7:0] ||
                    readback[8] !== expected_pin[0])
                    $fatal(1, "policy mismatch at vector %0d", count);
                count = count + 1;
            end
        end
        $fclose(fd);
        if (count != 2023) $fatal(1, "expected 2023 vectors, got %0d", count);
        $display("PASS AXI-Lite policy vectors=%0d", count);
        $finish;
    end
endmodule
