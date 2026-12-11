module aegis_recovery (
    clear,
    clock,
    word,
    res_ready,
    word_valid,
    word_ready,
    status_valid,
    status,
    status_word,
    start,
    fault,
    state,
    hdr_w0,
    hdr_w1,
    hdr_w2
);

    input clear;
    input clock;
    input [31:0] word;
    input res_ready;
    input word_valid;
    output word_ready;
    output status_valid;
    output [7:0] status;
    output [31:0] status_word;
    output start;
    output fault;
    output [2:0] state;
    output [31:0] hdr_w0;
    output [31:0] hdr_w1;
    output [31:0] hdr_w2;

    /* signal declarations */
    wire [2:0] _21 = 3'b101;
    wire _22;
    wire [7:0] _100 = 8'b00000000;
    wire _101;
    wire _102;
    wire [7:0] _104 = 8'b00000000;
    wire [15:0] _105;
    wire [15:0] _103;
    wire [31:0] _106;
    wire [7:0] _98 = 8'b00000001;
    wire [7:0] _96 = 8'b00000010;
    wire [7:0] _94 = 8'b00000011;
    wire [7:0] _92 = 8'b00000100;
    wire [7:0] _90 = 8'b00000101;
    wire [7:0] _88 = 8'b00000110;
    wire [7:0] _87 = 8'b00000000;
    wire [2:0] _121 = 3'b010;
    wire _122;
    wire _123;
    wire [31:0] _108 = 32'b00000000000000000000000000000000;
    wire [31:0] _107 = 32'b00000000000000000000000000000000;
    reg [31:0] _124;
    wire [31:0] _8;
    wire [31:0] _85 = 32'b00000000000011110100001001000000;
    wire _86;
    wire [7:0] _89;
    wire [15:0] _80 = 16'b0000000000000000;
    wire _81;
    wire _82;
    wire _83;
    wire [15:0] _76 = 16'b0000000000010000;
    wire _77;
    wire [15:0] _74 = 16'b0000000000000000;
    wire _75;
    wire _78;
    wire _79;
    wire _84;
    wire [7:0] _91;
    wire [3:0] _68 = 4'b0000;
    wire _69;
    wire _70;
    wire _71;
    wire [3:0] _63 = 4'b0001;
    wire _64;
    wire _65;
    wire [3:0] _61 = 4'b0011;
    wire _62;
    wire _66;
    wire [3:0] _57 = 4'b0000;
    wire [3:0] _56;
    wire _58;
    wire _59;
    wire [3:0] _54 = 4'b0001;
    wire _55;
    wire _60;
    wire _67;
    wire _72;
    wire [7:0] _93;
    wire [3:0] _49 = 4'b0001;
    wire _50;
    wire _51;
    wire [3:0] _47 = 4'b0011;
    wire _48;
    wire _52;
    wire [3:0] _43 = 4'b0000;
    wire [3:0] _42;
    wire _44;
    wire _45;
    wire [3:0] _40 = 4'b0001;
    wire _41;
    wire _46;
    wire _53;
    wire [7:0] _95;
    wire [3:0] _36 = 4'b0010;
    wire _37;
    wire _38;
    wire _39;
    wire [7:0] _97;
    wire _29;
    wire [7:0] _99;
    wire [2:0] _117 = 3'b100;
    wire _118;
    wire [2:0] _114 = 3'b010;
    wire _115;
    wire [2:0] _111 = 3'b001;
    wire _112;
    wire [2:0] _109 = 3'b000;
    wire [2:0] _196 = 3'b000;
    wire [2:0] _195 = 3'b000;
    wire [2:0] _193 = 3'b000;
    wire [2:0] _192 = 3'b000;
    wire [2:0] _191 = 3'b101;
    wire [2:0] _189 = 3'b000;
    wire [2:0] _188 = 3'b100;
    wire [2:0] _185 = 3'b001;
    wire vdd = 1'b1;
    wire [2:0] _151 = 3'b000;
    wire [2:0] _150 = 3'b000;
    wire [2:0] _128 = 3'b001;
    wire [2:0] _129;
    wire [2:0] _125 = 3'b100;
    wire _126;
    wire _127;
    wire [2:0] _130;
    wire [2:0] _23 = 3'b011;
    wire _24;
    wire _25;
    wire [2:0] _149;
    reg [2:0] _153;
    wire [2:0] _11;
    wire _186;
    wire _187;
    wire [2:0] _190;
    wire [2:0] _182 = 3'b101;
    wire [2:0] _180 = 3'b000;
    wire [2:0] _179 = 3'b100;
    wire [2:0] _177 = 3'b000;
    wire [4:0] _143 = 5'b00011;
    wire [4:0] _142;
    wire [4:0] _144;
    wire [2:0] _145;
    wire [1:0] _141 = 2'b00;
    wire [4:0] _146;
    wire [2:0] _147;
    wire [2:0] _140 = 3'b000;
    wire [15:0] _136 = 16'b0000000000010000;
    wire _137;
    wire _138;
    wire [15:0] _132 = 16'b0000000000000000;
    wire [2:0] _156 = 3'b001;
    wire _157;
    wire _158;
    wire [31:0] _155 = 32'b00000000000000000000000000000000;
    wire [31:0] _154 = 32'b00000000000000000000000000000000;
    reg [31:0] _159;
    wire [31:0] _12;
    wire [15:0] _73;
    wire _133;
    wire _134;
    wire [3:0] _33 = 4'b0011;
    wire _34;
    wire [3:0] _31 = 4'b0001;
    wire [3:0] _30;
    wire _32;
    wire _35;
    wire _131;
    wire _135;
    wire _139;
    wire [2:0] _148;
    wire _178;
    wire [2:0] _181;
    wire [7:0] _27 = 8'b10100101;
    wire [2:0] _162 = 3'b000;
    wire _163;
    wire _164;
    wire [31:0] _161 = 32'b00000000000000000000000000000000;
    wire [31:0] _160 = 32'b00000000000000000000000000000000;
    reg [31:0] _165;
    wire [31:0] _16;
    wire [7:0] _26;
    wire _28;
    wire _176;
    wire [2:0] _183;
    wire [2:0] _175 = 3'b011;
    wire [2:0] _184;
    wire [2:0] _173 = 3'b011;
    wire [2:0] _172 = 3'b010;
    wire [2:0] _174;
    wire [2:0] _170 = 3'b010;
    wire [2:0] _169 = 3'b001;
    wire [2:0] _171;
    wire [2:0] _167 = 3'b001;
    wire [2:0] _166 = 3'b000;
    wire _120;
    wire [2:0] _168;
    reg [2:0] _194;
    reg [2:0] _197;
    wire [2:0] _19;
    wire _110;
    wire _113;
    wire _116;
    wire _119;

    /* logic */
    assign _22 = _19 == _21;
    assign _101 = _99 == _100;
    assign _102 = _25 & _101;
    assign _105 = { _99, _104 };
    assign _103 = _12[31:16];
    assign _106 = { _103, _105 };
    assign _122 = _19 == _121;
    assign _123 = _120 & _122;
    always @(posedge clock) begin
        if (clear)
            _124 <= _108;
        else
            if (_123)
                _124 <= word;
    end
    assign _8 = _124;
    assign _86 = _85 < _8;
    assign _89 = _86 ? _88 : _87;
    assign _81 = _73 == _80;
    assign _82 = ~ _81;
    assign _83 = _37 & _82;
    assign _77 = _76 < _73;
    assign _75 = _73 == _74;
    assign _78 = _75 | _77;
    assign _79 = _35 & _78;
    assign _84 = _79 | _83;
    assign _91 = _84 ? _90 : _89;
    assign _69 = _56 == _68;
    assign _70 = ~ _69;
    assign _71 = _37 & _70;
    assign _64 = _56 == _63;
    assign _65 = ~ _64;
    assign _62 = _30 == _61;
    assign _66 = _62 & _65;
    assign _56 = _16[15:12];
    assign _58 = _56 == _57;
    assign _59 = ~ _58;
    assign _55 = _30 == _54;
    assign _60 = _55 & _59;
    assign _67 = _60 | _66;
    assign _72 = _67 | _71;
    assign _93 = _72 ? _92 : _91;
    assign _50 = _42 == _49;
    assign _51 = ~ _50;
    assign _48 = _30 == _47;
    assign _52 = _48 & _51;
    assign _42 = _16[19:16];
    assign _44 = _42 == _43;
    assign _45 = ~ _44;
    assign _41 = _30 == _40;
    assign _46 = _41 & _45;
    assign _53 = _46 | _52;
    assign _95 = _53 ? _94 : _93;
    assign _37 = _30 == _36;
    assign _38 = _35 | _37;
    assign _39 = ~ _38;
    assign _97 = _39 ? _96 : _95;
    assign _29 = ~ _28;
    assign _99 = _29 ? _98 : _97;
    assign _118 = _19 == _117;
    assign _115 = _19 == _114;
    assign _112 = _19 == _111;
    assign _129 = _11 - _128;
    assign _126 = _19 == _125;
    assign _127 = _120 & _126;
    assign _130 = _127 ? _129 : _11;
    assign _24 = _19 == _23;
    assign _25 = _24 & res_ready;
    assign _149 = _25 ? _148 : _130;
    always @(posedge clock) begin
        if (clear)
            _153 <= _151;
        else
            _153 <= _149;
    end
    assign _11 = _153;
    assign _186 = _11 == _185;
    assign _187 = _120 & _186;
    assign _190 = _187 ? _189 : _188;
    assign _142 = _73[4:0];
    assign _144 = _142 + _143;
    assign _145 = _144[4:2];
    assign _146 = { _141, _145 };
    assign _147 = _146[2:0];
    assign _137 = _136 < _73;
    assign _138 = ~ _137;
    assign _157 = _19 == _156;
    assign _158 = _120 & _157;
    always @(posedge clock) begin
        if (clear)
            _159 <= _155;
        else
            if (_158)
                _159 <= word;
    end
    assign _12 = _159;
    assign _73 = _12[15:0];
    assign _133 = _73 == _132;
    assign _134 = ~ _133;
    assign _34 = _30 == _33;
    assign _30 = _16[23:20];
    assign _32 = _30 == _31;
    assign _35 = _32 | _34;
    assign _131 = _28 & _35;
    assign _135 = _131 & _134;
    assign _139 = _135 & _138;
    assign _148 = _139 ? _147 : _140;
    assign _178 = _148 == _177;
    assign _181 = _178 ? _180 : _179;
    assign _163 = _19 == _162;
    assign _164 = _120 & _163;
    always @(posedge clock) begin
        if (clear)
            _165 <= _161;
        else
            if (_164)
                _165 <= word;
    end
    assign _16 = _165;
    assign _26 = _16[31:24];
    assign _28 = _26 == _27;
    assign _176 = ~ _28;
    assign _183 = _176 ? _182 : _181;
    assign _184 = res_ready ? _183 : _175;
    assign _174 = _120 ? _173 : _172;
    assign _171 = _120 ? _170 : _169;
    assign _120 = word_valid & _119;
    assign _168 = _120 ? _167 : _166;
    always @* begin
        case (_19)
        0: _194 <= _168;
        1: _194 <= _171;
        2: _194 <= _174;
        3: _194 <= _184;
        4: _194 <= _190;
        5: _194 <= _191;
        6: _194 <= _192;
        default: _194 <= _193;
        endcase
    end
    always @(posedge clock) begin
        if (clear)
            _197 <= _196;
        else
            _197 <= _194;
    end
    assign _19 = _197;
    assign _110 = _19 == _109;
    assign _113 = _110 | _112;
    assign _116 = _113 | _115;
    assign _119 = _116 | _118;

    /* aliases */

    /* output assignments */
    assign word_ready = _119;
    assign status_valid = _25;
    assign status = _99;
    assign status_word = _106;
    assign start = _102;
    assign fault = _22;
    assign state = _19;
    assign hdr_w0 = _16;
    assign hdr_w1 = _12;
    assign hdr_w2 = _8;

endmodule
