module aegis_policy_axil (
    input  wire        s_axi_aclk,
    input  wire        s_axi_aresetn,
    input  wire [31:0] s_axi_awaddr,
    input  wire        s_axi_awvalid,
    output wire        s_axi_awready,
    input  wire [31:0] s_axi_wdata,
    input  wire [3:0]  s_axi_wstrb,
    input  wire        s_axi_wvalid,
    output wire        s_axi_wready,
    output reg  [1:0]  s_axi_bresp,
    output reg         s_axi_bvalid,
    input  wire        s_axi_bready,
    input  wire [31:0] s_axi_araddr,
    input  wire        s_axi_arvalid,
    output wire        s_axi_arready,
    output reg  [31:0] s_axi_rdata,
    output reg  [1:0]  s_axi_rresp,
    output reg         s_axi_rvalid,
    input  wire        s_axi_rready,
    output reg         command_valid,
    output reg  [31:0] command_w0,
    output reg  [31:0] command_w1,
    output reg  [31:0] command_w2,
    output reg  [7:0]  last_status,
    output reg         last_accept
);
    localparam [31:0] ADDR_W0     = 32'h0000_0000;
    localparam [31:0] ADDR_W1     = 32'h0000_0004;
    localparam [31:0] ADDR_W2     = 32'h0000_0008;
    localparam [31:0] ADDR_CTRL   = 32'h0000_000C;
    localparam [31:0] ADDR_STATUS = 32'h0000_0010;

    reg [31:0] req_w0;
    reg [31:0] req_w1;
    reg [31:0] req_w2;
    reg        aw_pending;
    reg [31:0] awaddr_q;
    reg        w_pending;
    reg [31:0] wdata_q;
    reg [3:0]  wstrb_q;

    wire [7:0] policy_status;
    wire policy_pin_en;
    wire write_aw_fire = s_axi_awvalid && s_axi_awready;
    wire write_w_fire = s_axi_wvalid && s_axi_wready;
    wire write_fire = (aw_pending || write_aw_fire) &&
                      (w_pending || write_w_fire);
    wire [31:0] write_addr = aw_pending ? awaddr_q : s_axi_awaddr;
    wire [31:0] write_data = w_pending ? wdata_q : s_axi_wdata;
    wire [3:0] write_strb = w_pending ? wstrb_q : s_axi_wstrb;

    assign s_axi_awready = !aw_pending && !s_axi_bvalid;
    assign s_axi_wready  = !w_pending && !s_axi_bvalid;
    assign s_axi_arready = !s_axi_rvalid;

    policy_fsm policy (
        .w0(req_w0),
        .w1(req_w1),
        .w2(req_w2),
        .status(policy_status),
        .pin_en(policy_pin_en),
        .viol_len(),
        .viol_timeout(),
        .viol_proto(),
        .viol_endpoint(),
        .viol_code()
    );

    integer i;
    always @(posedge s_axi_aclk) begin
        if (!s_axi_aresetn) begin
            req_w0 <= 32'b0;
            req_w1 <= 32'b0;
            req_w2 <= 32'b0;
            aw_pending <= 1'b0;
            awaddr_q <= 32'b0;
            w_pending <= 1'b0;
            wdata_q <= 32'b0;
            wstrb_q <= 4'b0;
            s_axi_bresp <= 2'b00;
            s_axi_bvalid <= 1'b0;
            s_axi_rdata <= 32'b0;
            s_axi_rresp <= 2'b00;
            s_axi_rvalid <= 1'b0;
            command_valid <= 1'b0;
            command_w0 <= 32'b0;
            command_w1 <= 32'b0;
            command_w2 <= 32'b0;
            last_status <= 8'b0;
            last_accept <= 1'b0;
        end else begin
            command_valid <= 1'b0;

            if (s_axi_bvalid && s_axi_bready)
                s_axi_bvalid <= 1'b0;

            if (write_aw_fire) begin
                aw_pending <= 1'b1;
                awaddr_q <= s_axi_awaddr;
            end
            if (write_w_fire) begin
                w_pending <= 1'b1;
                wdata_q <= s_axi_wdata;
                wstrb_q <= s_axi_wstrb;
            end

            if (write_fire) begin
                aw_pending <= 1'b0;
                w_pending <= 1'b0;
                s_axi_bvalid <= 1'b1;
                s_axi_bresp <= 2'b00;
                case (write_addr)
                    ADDR_W0, ADDR_W1, ADDR_W2: begin
                        for (i = 0; i < 4; i = i + 1) begin
                            if (write_strb[i]) begin
                                case (write_addr)
                                    ADDR_W0: req_w0[i*8 +: 8] <= write_data[i*8 +: 8];
                                    ADDR_W1: req_w1[i*8 +: 8] <= write_data[i*8 +: 8];
                                    ADDR_W2: req_w2[i*8 +: 8] <= write_data[i*8 +: 8];
                                endcase
                            end
                        end
                    end
                    ADDR_CTRL: begin
                        if (write_strb[0] && write_data[0]) begin
                            command_w0 <= req_w0;
                            command_w1 <= req_w1;
                            command_w2 <= req_w2;
                            command_valid <= 1'b1;
                            last_status <= policy_status;
                            last_accept <= policy_pin_en;
                        end
                    end
                    default: s_axi_bresp <= 2'b11;
                endcase
            end

            if (s_axi_rvalid && s_axi_rready)
                s_axi_rvalid <= 1'b0;

            if (s_axi_arvalid && s_axi_arready) begin
                s_axi_rvalid <= 1'b1;
                s_axi_rresp <= 2'b00;
                case (s_axi_araddr)
                    ADDR_W0: s_axi_rdata <= req_w0;
                    ADDR_W1: s_axi_rdata <= req_w1;
                    ADDR_W2: s_axi_rdata <= req_w2;
                    ADDR_CTRL: s_axi_rdata <= 32'b0;
                    ADDR_STATUS: s_axi_rdata <= {22'b0, command_valid, last_accept, last_status};
                    default: begin
                        s_axi_rdata <= 32'b0;
                        s_axi_rresp <= 2'b11;
                    end
                endcase
            end
        end
    end
endmodule
