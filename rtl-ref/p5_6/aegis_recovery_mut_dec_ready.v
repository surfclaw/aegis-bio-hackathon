module aegis_recovery (
    clear,
    clock,
    word,
    res_ready,
    word_valid,
    recover,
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
    input recover;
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
    wire [2:0] _22 = 3'b101;
    wire _23;
    wire [7:0] _101 = 8'b00000000;
    wire _102;
    wire _103;
    wire [7:0] _105 = 8'b00000000;
    wire [15:0] _106;
    wire [15:0] _104;
    wire [31:0] _107;
    wire [7:0] _99 = 8'b00000001;
    wire [7:0] _97 = 8'b00000010;
    wire [7:0] _95 = 8'b00000011;
    wire [7:0] _93 = 8'b00000100;
    wire [7:0] _91 = 8'b00000101;
    wire [7:0] _89 = 8'b00000110;
    wire [7:0] _88 = 8'b00000000;
    wire [2:0] _125 = 3'b010;
    wire _126;
    wire _127;
    wire [31:0] _109 = 32'b00000000000000000000000000000000;
    wire [31:0] _108 = 32'b00000000000000000000000000000000;
    reg [31:0] _128;
    wire [31:0] _8;
    wire [31:0] _86 = 32'b00000000000011110100001001000000;
    wire _87;
    wire [7:0] _90;
    wire [15:0] _81 = 16'b0000000000000000;
    wire _82;
    wire _83;
    wire _84;
    wire [15:0] _77 = 16'b0000000000010000;
    wire _78;
    wire [15:0] _75 = 16'b0000000000000000;
    wire _76;
    wire _79;
    wire _80;
    wire _85;
    wire [7:0] _92;
    wire [3:0] _69 = 4'b0000;
    wire _70;
    wire _71;
    wire _72;
    wire [3:0] _64 = 4'b0001;
    wire _65;
    wire _66;
    wire [3:0] _62 = 4'b0011;
    wire _63;
    wire _67;
    wire [3:0] _58 = 4'b0000;
    wire [3:0] _57;
    wire _59;
    wire _60;
    wire [3:0] _55 = 4'b0001;
    wire _56;
    wire _61;
    wire _68;
    wire _73;
    wire [7:0] _94;
    wire [3:0] _50 = 4'b0001;
    wire _51;
    wire _52;
    wire [3:0] _48 = 4'b0011;
    wire _49;
    wire _53;
    wire [3:0] _44 = 4'b0000;
    wire [3:0] _43;
    wire _45;
    wire _46;
    wire [3:0] _41 = 4'b0001;
    wire _42;
    wire _47;
    wire _54;
    wire [7:0] _96;
    wire [3:0] _37 = 4'b0010;
    wire _38;
    wire _39;
    wire _40;
    wire [7:0] _98;
    wire _30;
    wire [7:0] _100;
    wire [2:0] _121 = 3'b011;
    wire _122;
    wire [2:0] _118 = 3'b100;
    wire _119;
    wire [2:0] _115 = 3'b010;
    wire _116;
    wire [2:0] _112 = 3'b001;
    wire _113;
    wire [2:0] _110 = 3'b000;
    wire [2:0] _202 = 3'b000;
    wire [2:0] _201 = 3'b000;
    wire [2:0] _199 = 3'b000;
    wire [2:0] _197 = 3'b000;
    wire [2:0] _196 = 3'b000;
    wire [2:0] _195 = 3'b101;
    wire [2:0] _193 = 3'b000;
    wire [2:0] _192 = 3'b100;
    wire [2:0] _189 = 3'b001;
    wire vdd = 1'b1;
    wire [2:0] _155 = 3'b000;
    wire [2:0] _154 = 3'b000;
    wire [2:0] _132 = 3'b001;
    wire [2:0] _133;
    wire [2:0] _129 = 3'b100;
    wire _130;
    wire _131;
    wire [2:0] _134;
    wire [2:0] _24 = 3'b011;
    wire _25;
    wire _26;
    wire [2:0] _153;
    reg [2:0] _157;
    wire [2:0] _11;
    wire _190;
    wire _191;
    wire [2:0] _194;
    wire [2:0] _186 = 3'b101;
    wire [2:0] _184 = 3'b000;
    wire [2:0] _183 = 3'b100;
    wire [2:0] _181 = 3'b000;
    wire [4:0] _147 = 5'b00011;
    wire [4:0] _146;
    wire [4:0] _148;
    wire [2:0] _149;
    wire [1:0] _145 = 2'b00;
    wire [4:0] _150;
    wire [2:0] _151;
    wire [2:0] _144 = 3'b000;
    wire [15:0] _140 = 16'b0000000000010000;
    wire _141;
    wire _142;
    wire [15:0] _136 = 16'b0000000000000000;
    wire [2:0] _160 = 3'b001;
    wire _161;
    wire _162;
    wire [31:0] _159 = 32'b00000000000000000000000000000000;
    wire [31:0] _158 = 32'b00000000000000000000000000000000;
    reg [31:0] _163;
    wire [31:0] _12;
    wire [15:0] _74;
    wire _137;
    wire _138;
    wire [3:0] _34 = 4'b0011;
    wire _35;
    wire [3:0] _32 = 4'b0001;
    wire [3:0] _31;
    wire _33;
    wire _36;
    wire _135;
    wire _139;
    wire _143;
    wire [2:0] _152;
    wire _182;
    wire [2:0] _185;
    wire [7:0] _28 = 8'b10100101;
    wire [2:0] _166 = 3'b000;
    wire _167;
    wire _168;
    wire [31:0] _165 = 32'b00000000000000000000000000000000;
    wire [31:0] _164 = 32'b00000000000000000000000000000000;
    reg [31:0] _169;
    wire [31:0] _16;
    wire [7:0] _27;
    wire _29;
    wire _180;
    wire [2:0] _187;
    wire [2:0] _179 = 3'b011;
    wire [2:0] _188;
    wire [2:0] _177 = 3'b011;
    wire [2:0] _176 = 3'b010;
    wire [2:0] _178;
    wire [2:0] _174 = 3'b010;
    wire [2:0] _173 = 3'b001;
    wire [2:0] _175;
    wire [2:0] _171 = 3'b001;
    wire [2:0] _170 = 3'b000;
    wire _124;
    wire [2:0] _172;
    reg [2:0] _198;
    wire [2:0] _200;
    reg [2:0] _203;
    wire [2:0] _20;
    wire _111;
    wire _114;
    wire _117;
    wire _120;
    wire _123;

    /* logic */
    assign _23 = _20 == _22;
    assign _102 = _100 == _101;
    assign _103 = _26 & _102;
    assign _106 = { _100, _105 };
    assign _104 = _12[31:16];
    assign _107 = { _104, _106 };
    assign _126 = _20 == _125;
    assign _127 = _124 & _126;
    always @(posedge clock) begin
        if (clear)
            _128 <= _109;
        else
            if (_127)
                _128 <= word;
    end
    assign _8 = _128;
    assign _87 = _86 < _8;
    assign _90 = _87 ? _89 : _88;
    assign _82 = _74 == _81;
    assign _83 = ~ _82;
    assign _84 = _38 & _83;
    assign _78 = _77 < _74;
    assign _76 = _74 == _75;
    assign _79 = _76 | _78;
    assign _80 = _36 & _79;
    assign _85 = _80 | _84;
    assign _92 = _85 ? _91 : _90;
    assign _70 = _57 == _69;
    assign _71 = ~ _70;
    assign _72 = _38 & _71;
    assign _65 = _57 == _64;
    assign _66 = ~ _65;
    assign _63 = _31 == _62;
    assign _67 = _63 & _66;
    assign _57 = _16[15:12];
    assign _59 = _57 == _58;
    assign _60 = ~ _59;
    assign _56 = _31 == _55;
    assign _61 = _56 & _60;
    assign _68 = _61 | _67;
    assign _73 = _68 | _72;
    assign _94 = _73 ? _93 : _92;
    assign _51 = _43 == _50;
    assign _52 = ~ _51;
    assign _49 = _31 == _48;
    assign _53 = _49 & _52;
    assign _43 = _16[19:16];
    assign _45 = _43 == _44;
    assign _46 = ~ _45;
    assign _42 = _31 == _41;
    assign _47 = _42 & _46;
    assign _54 = _47 | _53;
    assign _96 = _54 ? _95 : _94;
    assign _38 = _31 == _37;
    assign _39 = _36 | _38;
    assign _40 = ~ _39;
    assign _98 = _40 ? _97 : _96;
    assign _30 = ~ _29;
    assign _100 = _30 ? _99 : _98;
    assign _122 = _20 == _121;
    assign _119 = _20 == _118;
    assign _116 = _20 == _115;
    assign _113 = _20 == _112;
    assign _133 = _11 - _132;
    assign _130 = _20 == _129;
    assign _131 = _124 & _130;
    assign _134 = _131 ? _133 : _11;
    assign _25 = _20 == _24;
    assign _26 = _25 & res_ready;
    assign _153 = _26 ? _152 : _134;
    always @(posedge clock) begin
        if (clear)
            _157 <= _155;
        else
            _157 <= _153;
    end
    assign _11 = _157;
    assign _190 = _11 == _189;
    assign _191 = _124 & _190;
    assign _194 = _191 ? _193 : _192;
    assign _146 = _74[4:0];
    assign _148 = _146 + _147;
    assign _149 = _148[4:2];
    assign _150 = { _145, _149 };
    assign _151 = _150[2:0];
    assign _141 = _140 < _74;
    assign _142 = ~ _141;
    assign _161 = _20 == _160;
    assign _162 = _124 & _161;
    always @(posedge clock) begin
        if (clear)
            _163 <= _159;
        else
            if (_162)
                _163 <= word;
    end
    assign _12 = _163;
    assign _74 = _12[15:0];
    assign _137 = _74 == _136;
    assign _138 = ~ _137;
    assign _35 = _31 == _34;
    assign _31 = _16[23:20];
    assign _33 = _31 == _32;
    assign _36 = _33 | _35;
    assign _135 = _29 & _36;
    assign _139 = _135 & _138;
    assign _143 = _139 & _142;
    assign _152 = _143 ? _151 : _144;
    assign _182 = _152 == _181;
    assign _185 = _182 ? _184 : _183;
    assign _167 = _20 == _166;
    assign _168 = _124 & _167;
    always @(posedge clock) begin
        if (clear)
            _169 <= _165;
        else
            if (_168)
                _169 <= word;
    end
    assign _16 = _169;
    assign _27 = _16[31:24];
    assign _29 = _27 == _28;
    assign _180 = ~ _29;
    assign _187 = _180 ? _186 : _185;
    assign _188 = res_ready ? _187 : _179;
    assign _178 = _124 ? _177 : _176;
    assign _175 = _124 ? _174 : _173;
    assign _124 = word_valid & _123;
    assign _172 = _124 ? _171 : _170;
    always @* begin
        case (_20)
        0: _198 <= _172;
        1: _198 <= _175;
        2: _198 <= _178;
        3: _198 <= _188;
        4: _198 <= _194;
        5: _198 <= _195;
        6: _198 <= _196;
        default: _198 <= _197;
        endcase
    end
    assign _200 = recover ? _199 : _198;
    always @(posedge clock) begin
        if (clear)
            _203 <= _202;
        else
            _203 <= _200;
    end
    assign _20 = _203;
    assign _111 = _20 == _110;
    assign _114 = _111 | _113;
    assign _117 = _114 | _116;
    assign _120 = _117 | _119;
    assign _123 = _120 | _122;

    /* aliases */

    /* output assignments */
    assign word_ready = _123;
    assign status_valid = _26;
    assign status = _100;
    assign status_word = _107;
    assign start = _103;
    assign fault = _23;
    assign state = _20;
    assign hdr_w0 = _16;
    assign hdr_w1 = _12;
    assign hdr_w2 = _8;

endmodule
