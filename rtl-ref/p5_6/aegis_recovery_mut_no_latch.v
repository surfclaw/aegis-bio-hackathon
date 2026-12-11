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
    wire [2:0] _122 = 3'b010;
    wire _123;
    wire _124;
    wire [31:0] _109 = 32'b00000000000000000000000000000000;
    wire [31:0] _108 = 32'b00000000000000000000000000000000;
    reg [31:0] _125;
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
    wire [2:0] _118 = 3'b100;
    wire _119;
    wire [2:0] _115 = 3'b010;
    wire _116;
    wire [2:0] _112 = 3'b001;
    wire _113;
    wire [2:0] _110 = 3'b000;
    wire [2:0] _199 = 3'b000;
    wire [2:0] _198 = 3'b000;
    wire [2:0] _196 = 3'b000;
    wire [2:0] _194 = 3'b000;
    wire [2:0] _193 = 3'b000;
    wire [2:0] _192 = 3'b101;
    wire [2:0] _190 = 3'b000;
    wire [2:0] _189 = 3'b100;
    wire [2:0] _186 = 3'b001;
    wire vdd = 1'b1;
    wire [2:0] _152 = 3'b000;
    wire [2:0] _151 = 3'b000;
    wire [2:0] _129 = 3'b001;
    wire [2:0] _130;
    wire [2:0] _126 = 3'b100;
    wire _127;
    wire _128;
    wire [2:0] _131;
    wire [2:0] _24 = 3'b011;
    wire _25;
    wire _26;
    wire [2:0] _150;
    reg [2:0] _154;
    wire [2:0] _11;
    wire _187;
    wire _188;
    wire [2:0] _191;
    wire [2:0] _183 = 3'b000;
    wire [2:0] _181 = 3'b000;
    wire [2:0] _180 = 3'b100;
    wire [2:0] _178 = 3'b000;
    wire [4:0] _144 = 5'b00011;
    wire [4:0] _143;
    wire [4:0] _145;
    wire [2:0] _146;
    wire [1:0] _142 = 2'b00;
    wire [4:0] _147;
    wire [2:0] _148;
    wire [2:0] _141 = 3'b000;
    wire [15:0] _137 = 16'b0000000000010000;
    wire _138;
    wire _139;
    wire [15:0] _133 = 16'b0000000000000000;
    wire [2:0] _157 = 3'b001;
    wire _158;
    wire _159;
    wire [31:0] _156 = 32'b00000000000000000000000000000000;
    wire [31:0] _155 = 32'b00000000000000000000000000000000;
    reg [31:0] _160;
    wire [31:0] _12;
    wire [15:0] _74;
    wire _134;
    wire _135;
    wire [3:0] _34 = 4'b0011;
    wire _35;
    wire [3:0] _32 = 4'b0001;
    wire [3:0] _31;
    wire _33;
    wire _36;
    wire _132;
    wire _136;
    wire _140;
    wire [2:0] _149;
    wire _179;
    wire [2:0] _182;
    wire [7:0] _28 = 8'b10100101;
    wire [2:0] _163 = 3'b000;
    wire _164;
    wire _165;
    wire [31:0] _162 = 32'b00000000000000000000000000000000;
    wire [31:0] _161 = 32'b00000000000000000000000000000000;
    reg [31:0] _166;
    wire [31:0] _16;
    wire [7:0] _27;
    wire _29;
    wire _177;
    wire [2:0] _184;
    wire [2:0] _176 = 3'b011;
    wire [2:0] _185;
    wire [2:0] _174 = 3'b011;
    wire [2:0] _173 = 3'b010;
    wire [2:0] _175;
    wire [2:0] _171 = 3'b010;
    wire [2:0] _170 = 3'b001;
    wire [2:0] _172;
    wire [2:0] _168 = 3'b001;
    wire [2:0] _167 = 3'b000;
    wire _121;
    wire [2:0] _169;
    reg [2:0] _195;
    wire [2:0] _197;
    reg [2:0] _200;
    wire [2:0] _20;
    wire _111;
    wire _114;
    wire _117;
    wire _120;

    /* logic */
    assign _23 = _20 == _22;
    assign _102 = _100 == _101;
    assign _103 = _26 & _102;
    assign _106 = { _100, _105 };
    assign _104 = _12[31:16];
    assign _107 = { _104, _106 };
    assign _123 = _20 == _122;
    assign _124 = _121 & _123;
    always @(posedge clock) begin
        if (clear)
            _125 <= _109;
        else
            if (_124)
                _125 <= word;
    end
    assign _8 = _125;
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
    assign _119 = _20 == _118;
    assign _116 = _20 == _115;
    assign _113 = _20 == _112;
    assign _130 = _11 - _129;
    assign _127 = _20 == _126;
    assign _128 = _121 & _127;
    assign _131 = _128 ? _130 : _11;
    assign _25 = _20 == _24;
    assign _26 = _25 & res_ready;
    assign _150 = _26 ? _149 : _131;
    always @(posedge clock) begin
        if (clear)
            _154 <= _152;
        else
            _154 <= _150;
    end
    assign _11 = _154;
    assign _187 = _11 == _186;
    assign _188 = _121 & _187;
    assign _191 = _188 ? _190 : _189;
    assign _143 = _74[4:0];
    assign _145 = _143 + _144;
    assign _146 = _145[4:2];
    assign _147 = { _142, _146 };
    assign _148 = _147[2:0];
    assign _138 = _137 < _74;
    assign _139 = ~ _138;
    assign _158 = _20 == _157;
    assign _159 = _121 & _158;
    always @(posedge clock) begin
        if (clear)
            _160 <= _156;
        else
            if (_159)
                _160 <= word;
    end
    assign _12 = _160;
    assign _74 = _12[15:0];
    assign _134 = _74 == _133;
    assign _135 = ~ _134;
    assign _35 = _31 == _34;
    assign _31 = _16[23:20];
    assign _33 = _31 == _32;
    assign _36 = _33 | _35;
    assign _132 = _29 & _36;
    assign _136 = _132 & _135;
    assign _140 = _136 & _139;
    assign _149 = _140 ? _148 : _141;
    assign _179 = _149 == _178;
    assign _182 = _179 ? _181 : _180;
    assign _164 = _20 == _163;
    assign _165 = _121 & _164;
    always @(posedge clock) begin
        if (clear)
            _166 <= _162;
        else
            if (_165)
                _166 <= word;
    end
    assign _16 = _166;
    assign _27 = _16[31:24];
    assign _29 = _27 == _28;
    assign _177 = ~ _29;
    assign _184 = _177 ? _183 : _182;
    assign _185 = res_ready ? _184 : _176;
    assign _175 = _121 ? _174 : _173;
    assign _172 = _121 ? _171 : _170;
    assign _121 = word_valid & _120;
    assign _169 = _121 ? _168 : _167;
    always @* begin
        case (_20)
        0: _195 <= _169;
        1: _195 <= _172;
        2: _195 <= _175;
        3: _195 <= _185;
        4: _195 <= _191;
        5: _195 <= _192;
        6: _195 <= _193;
        default: _195 <= _194;
        endcase
    end
    assign _197 = recover ? _196 : _195;
    always @(posedge clock) begin
        if (clear)
            _200 <= _199;
        else
            _200 <= _197;
    end
    assign _20 = _200;
    assign _111 = _20 == _110;
    assign _114 = _111 | _113;
    assign _117 = _114 | _116;
    assign _120 = _117 | _119;

    /* aliases */

    /* output assignments */
    assign word_ready = _120;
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
