// AEGIS-BIO spec v1.1.0 policy reference FSM (RTL reference, NOT the BIO RTL).
// Mirrors the firmware policy chain order in sw/aegis_spi/main.c /
// sw/aegis_uart/main.c and spec/transaction_spec.json policy_rules.
// Purely combinational over the 3-word header: used for yosys bounded proofs
// (sat -verify = combinational, depth-1) and as structural reference for the
// Hardcaml model. pin-inactivity on reject is proven at firmware level by
// scenario checks (sck_silent/cs_no_assert), not here.

module policy_fsm (
    input  [31:0] w0,   // [31:24]=magic [23:20]=opcode [19:16]=proto [15:12]=endpoint
    input  [31:0] w1,   // [31:16]=txn_id [15:0]=length
    input  [31:0] w2,   // timeout_quanta
    output [7:0]  status,
    output        pin_en,       // 1 => transaction accepted (pin activity allowed)
    output        viol_len,
    output        viol_timeout,
    output        viol_proto,
    output        viol_endpoint,
    output        viol_code
);

    localparam [7:0] ST_OK            = 8'd0;
    localparam [7:0] ST_BAD_MAGIC     = 8'd1;
    localparam [7:0] ST_BAD_OPCODE    = 8'd2;
    localparam [7:0] ST_BAD_PROTOCOL  = 8'd3;
    localparam [7:0] ST_BAD_ENDPOINT  = 8'd4;
    localparam [7:0] ST_BAD_LENGTH    = 8'd5;
    localparam [7:0] ST_BAD_TIMEOUT   = 8'd6;

    localparam [7:0]  MAGIC_B  = 8'hA5;
    localparam [31:0] OP_UART  = 32'd1;
    localparam [31:0] OP_PING  = 32'd2;
    localparam [31:0] OP_SPI   = 32'd3;
    localparam [31:0] PROTO_UART = 32'd0;
    localparam [31:0] PROTO_SPI  = 32'd1;
    localparam [31:0] EP_UART0   = 32'd0;
    localparam [31:0] EP_SPI0    = 32'd1;
    localparam [31:0] MAX_LEN    = 32'd16;
    localparam [31:0] MAX_TIMEOUT = 32'd1000000;

    wire [7:0] magic_b = w0[31:24];
    wire [3:0] opcode  = w0[23:20];
    wire [3:0] proto   = w0[19:16];
    wire [3:0] endpoint = w0[15:12];
    wire [15:0] length = w1[15:0];

    wire valid_opcode = (opcode == OP_UART[3:0]) || (opcode == OP_PING[3:0]) || (opcode == OP_SPI[3:0]);
    wire proto_ok =
        ((opcode == OP_UART[3:0]) && (proto == PROTO_UART[3:0])) ||
        ((opcode == OP_SPI[3:0])  && (proto == PROTO_SPI[3:0]))  ||
        (opcode == OP_PING[3:0]);
    wire endpoint_ok =
        ((opcode == OP_UART[3:0]) && (endpoint == EP_UART0[3:0])) ||
        ((opcode == OP_SPI[3:0])  && (endpoint == EP_SPI0[3:0]))  ||
        ((opcode == OP_PING[3:0]) && (endpoint == EP_UART0[3:0]));
    wire length_ok =
        ((opcode == OP_UART[3:0] || opcode == OP_SPI[3:0]) && (length != 16'd0) && (length <= MAX_LEN[15:0])) ||
        ((opcode == OP_PING[3:0]) && (length == 16'd0));
    wire timeout_ok = (w2 <= MAX_TIMEOUT);

    reg [7:0] status_r;
    always @* begin
        if (magic_b != MAGIC_B)
            status_r = ST_BAD_MAGIC;
        else if (!valid_opcode)
            status_r = ST_BAD_OPCODE;
        else if (!proto_ok)
            status_r = ST_BAD_PROTOCOL;
        else if (!endpoint_ok)
            status_r = ST_BAD_ENDPOINT;
        else if (!length_ok)
            status_r = ST_BAD_LENGTH;
        else if (!timeout_ok)
            status_r = ST_BAD_TIMEOUT;
        else
            status_r = ST_OK;
    end

    assign status   = status_r;
    assign pin_en   = (status_r == ST_OK);

    // Violation flags: 1 means the safety property is BROKEN (all must be 0).
    // accept ⇒ length_ok / timeout_ok / proto_ok / endpoint_ok
    assign viol_len      = pin_en & ~length_ok;
    assign viol_timeout  = pin_en & ~timeout_ok;
    assign viol_proto    = pin_en & ~proto_ok;
    assign viol_endpoint = pin_en & ~endpoint_ok;
    // status is always one of the 7 declared codes (structural, bounded check)
    assign viol_code     = (status_r > ST_BAD_TIMEOUT) ? 1'b1 : 1'b0;

endmodule
