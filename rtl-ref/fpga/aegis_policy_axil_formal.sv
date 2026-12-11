module aegis_policy_axil_formal (
    input wire clk,
    input wire resetn,
    input wire [31:0] awaddr,
    input wire awvalid,
    input wire [31:0] wdata,
    input wire [3:0] wstrb,
    input wire wvalid,
    input wire [31:0] araddr,
    input wire arvalid
);
    wire awready;
    wire wready;
    wire [1:0] bresp;
    wire bvalid;
    wire arready;
    wire [31:0] rdata;
    wire [1:0] rresp;
    wire rvalid;
    wire command_valid;
    wire [31:0] command_w0;
    wire [31:0] command_w1;
    wire [31:0] command_w2;
    wire [7:0] last_status;
    wire last_accept;
    wire [7:0] reference_status;
    wire reference_pin_en;
    reg started = 1'b0;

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
        .s_axi_bready(1'b1),
        .s_axi_araddr(araddr),
        .s_axi_arvalid(arvalid),
        .s_axi_arready(arready),
        .s_axi_rdata(rdata),
        .s_axi_rresp(rresp),
        .s_axi_rvalid(rvalid),
        .s_axi_rready(1'b1),
        .command_valid(command_valid),
        .command_w0(command_w0),
        .command_w1(command_w1),
        .command_w2(command_w2),
        .last_status(last_status),
        .last_accept(last_accept)
    );

    policy_fsm reference (
        .w0(command_w0),
        .w1(command_w1),
        .w2(command_w2),
        .status(reference_status),
        .pin_en(reference_pin_en),
        .viol_len(),
        .viol_timeout(),
        .viol_proto(),
        .viol_endpoint(),
        .viol_code()
    );

    always @(posedge clk) begin
        if (!resetn)
            started <= 1'b0;
        else if (command_valid)
            started <= 1'b1;
        if (started) begin
            assert(last_status == reference_status);
            assert(last_accept == reference_pin_en);
        end
    end
endmodule
