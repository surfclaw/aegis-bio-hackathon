module aegis_recovery_uart (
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
    wire [7:0] _103 = 8'b00000000;
    wire _104;
    wire _105;
    wire [7:0] _107 = 8'b00000000;
    wire [15:0] _108;
    wire [15:0] _106;
    wire [31:0] _109;
    wire [7:0] _101 = 8'b00000001;
    wire [7:0] _99 = 8'b00000010;
    wire [7:0] _97 = 8'b00000011;
    wire [7:0] _95 = 8'b00000100;
    wire [7:0] _93 = 8'b00000101;
    wire [7:0] _91 = 8'b00000110;
    wire [7:0] _90 = 8'b00000000;
    wire [2:0] _124 = 3'b010;
    wire _125;
    wire _126;
    wire [31:0] _111 = 32'b00000000000000000000000000000000;
    wire [31:0] _110 = 32'b00000000000000000000000000000000;
    reg [31:0] _127;
    wire [31:0] _8;
    wire [31:0] _88 = 32'b00000000000011110100001001000000;
    wire _89;
    wire [7:0] _92;
    wire [15:0] _83 = 16'b0000000000000000;
    wire _84;
    wire _85;
    wire _86;
    wire [15:0] _79 = 16'b0000000000010000;
    wire _80;
    wire [15:0] _77 = 16'b0000000000000000;
    wire _78;
    wire _81;
    wire _82;
    wire _87;
    wire [7:0] _94;
    wire [3:0] _66 = 4'b0000;
    wire _67;
    wire _68;
    wire _69;
    wire [3:0] _61 = 4'b0001;
    wire _62;
    wire _63;
    wire [3:0] _59 = 4'b0011;
    wire _60;
    wire _64;
    wire [3:0] _55 = 4'b0000;
    wire [3:0] _54;
    wire _56;
    wire _57;
    wire [3:0] _52 = 4'b0001;
    wire _53;
    wire _58;
    wire _65;
    wire _70;
    wire [7:0] _96;
    wire [3:0] _47 = 4'b0001;
    wire _48;
    wire _49;
    wire [3:0] _45 = 4'b0011;
    wire _46;
    wire _50;
    wire [3:0] _41 = 4'b0000;
    wire [3:0] _40;
    wire _42;
    wire _43;
    wire [3:0] _38 = 4'b0001;
    wire _39;
    wire _44;
    wire _51;
    wire [7:0] _98;
    wire [3:0] _34 = 4'b0010;
    wire _35;
    wire [3:0] _32 = 4'b0001;
    wire _33;
    wire _36;
    wire _37;
    wire [7:0] _100;
    wire _30;
    wire [7:0] _102;
    wire [2:0] _120 = 3'b100;
    wire _121;
    wire [2:0] _117 = 3'b010;
    wire _118;
    wire [2:0] _114 = 3'b001;
    wire _115;
    wire [2:0] _112 = 3'b000;
    wire [2:0] _201 = 3'b000;
    wire [2:0] _200 = 3'b000;
    wire [2:0] _198 = 3'b000;
    wire [2:0] _196 = 3'b000;
    wire [2:0] _195 = 3'b000;
    wire [2:0] _194 = 3'b101;
    wire [2:0] _192 = 3'b000;
    wire [2:0] _191 = 3'b100;
    wire [2:0] _188 = 3'b001;
    wire vdd = 1'b1;
    wire [2:0] _154 = 3'b000;
    wire [2:0] _153 = 3'b000;
    wire [2:0] _131 = 3'b001;
    wire [2:0] _132;
    wire [2:0] _128 = 3'b100;
    wire _129;
    wire _130;
    wire [2:0] _133;
    wire [2:0] _24 = 3'b011;
    wire _25;
    wire _26;
    wire [2:0] _152;
    reg [2:0] _156;
    wire [2:0] _11;
    wire _189;
    wire _190;
    wire [2:0] _193;
    wire [2:0] _185 = 3'b101;
    wire [2:0] _183 = 3'b000;
    wire [2:0] _182 = 3'b100;
    wire [2:0] _180 = 3'b000;
    wire [4:0] _146 = 5'b00011;
    wire [4:0] _145;
    wire [4:0] _147;
    wire [2:0] _148;
    wire [1:0] _144 = 2'b00;
    wire [4:0] _149;
    wire [2:0] _150;
    wire [2:0] _143 = 3'b000;
    wire [15:0] _139 = 16'b0000000000010000;
    wire _140;
    wire _141;
    wire [15:0] _135 = 16'b0000000000000000;
    wire [2:0] _159 = 3'b001;
    wire _160;
    wire _161;
    wire [31:0] _158 = 32'b00000000000000000000000000000000;
    wire [31:0] _157 = 32'b00000000000000000000000000000000;
    reg [31:0] _162;
    wire [31:0] _12;
    wire [15:0] _76;
    wire _136;
    wire _137;
    wire [3:0] _73 = 4'b0011;
    wire _74;
    wire [3:0] _71 = 4'b0001;
    wire [3:0] _31;
    wire _72;
    wire _75;
    wire _134;
    wire _138;
    wire _142;
    wire [2:0] _151;
    wire _181;
    wire [2:0] _184;
    wire [7:0] _28 = 8'b10100101;
    wire [2:0] _165 = 3'b000;
    wire _166;
    wire _167;
    wire [31:0] _164 = 32'b00000000000000000000000000000000;
    wire [31:0] _163 = 32'b00000000000000000000000000000000;
    reg [31:0] _168;
    wire [31:0] _16;
    wire [7:0] _27;
    wire _29;
    wire _179;
    wire [2:0] _186;
    wire [2:0] _178 = 3'b011;
    wire [2:0] _187;
    wire [2:0] _176 = 3'b011;
    wire [2:0] _175 = 3'b010;
    wire [2:0] _177;
    wire [2:0] _173 = 3'b010;
    wire [2:0] _172 = 3'b001;
    wire [2:0] _174;
    wire [2:0] _170 = 3'b001;
    wire [2:0] _169 = 3'b000;
    wire _123;
    wire [2:0] _171;
    reg [2:0] _197;
    wire [2:0] _199;
    reg [2:0] _202;
    wire [2:0] _20;
    wire _113;
    wire _116;
    wire _119;
    wire _122;

    /* logic */
    assign _23 = _20 == _22;
    assign _104 = _102 == _103;
    assign _105 = _26 & _104;
    assign _108 = { _102, _107 };
    assign _106 = _12[31:16];
    assign _109 = { _106, _108 };
    assign _125 = _20 == _124;
    assign _126 = _123 & _125;
    always @(posedge clock) begin
        if (clear)
            _127 <= _111;
        else
            if (_126)
                _127 <= word;
    end
    assign _8 = _127;
    assign _89 = _88 < _8;
    assign _92 = _89 ? _91 : _90;
    assign _84 = _76 == _83;
    assign _85 = ~ _84;
    assign _86 = _35 & _85;
    assign _80 = _79 < _76;
    assign _78 = _76 == _77;
    assign _81 = _78 | _80;
    assign _82 = _75 & _81;
    assign _87 = _82 | _86;
    assign _94 = _87 ? _93 : _92;
    assign _67 = _54 == _66;
    assign _68 = ~ _67;
    assign _69 = _35 & _68;
    assign _62 = _54 == _61;
    assign _63 = ~ _62;
    assign _60 = _31 == _59;
    assign _64 = _60 & _63;
    assign _54 = _16[15:12];
    assign _56 = _54 == _55;
    assign _57 = ~ _56;
    assign _53 = _31 == _52;
    assign _58 = _53 & _57;
    assign _65 = _58 | _64;
    assign _70 = _65 | _69;
    assign _96 = _70 ? _95 : _94;
    assign _48 = _40 == _47;
    assign _49 = ~ _48;
    assign _46 = _31 == _45;
    assign _50 = _46 & _49;
    assign _40 = _16[19:16];
    assign _42 = _40 == _41;
    assign _43 = ~ _42;
    assign _39 = _31 == _38;
    assign _44 = _39 & _43;
    assign _51 = _44 | _50;
    assign _98 = _51 ? _97 : _96;
    assign _35 = _31 == _34;
    assign _33 = _31 == _32;
    assign _36 = _33 | _35;
    assign _37 = ~ _36;
    assign _100 = _37 ? _99 : _98;
    assign _30 = ~ _29;
    assign _102 = _30 ? _101 : _100;
    assign _121 = _20 == _120;
    assign _118 = _20 == _117;
    assign _115 = _20 == _114;
    assign _132 = _11 - _131;
    assign _129 = _20 == _128;
    assign _130 = _123 & _129;
    assign _133 = _130 ? _132 : _11;
    assign _25 = _20 == _24;
    assign _26 = _25 & res_ready;
    assign _152 = _26 ? _151 : _133;
    always @(posedge clock) begin
        if (clear)
            _156 <= _154;
        else
            _156 <= _152;
    end
    assign _11 = _156;
    assign _189 = _11 == _188;
    assign _190 = _123 & _189;
    assign _193 = _190 ? _192 : _191;
    assign _145 = _76[4:0];
    assign _147 = _145 + _146;
    assign _148 = _147[4:2];
    assign _149 = { _144, _148 };
    assign _150 = _149[2:0];
    assign _140 = _139 < _76;
    assign _141 = ~ _140;
    assign _160 = _20 == _159;
    assign _161 = _123 & _160;
    always @(posedge clock) begin
        if (clear)
            _162 <= _158;
        else
            if (_161)
                _162 <= word;
    end
    assign _12 = _162;
    assign _76 = _12[15:0];
    assign _136 = _76 == _135;
    assign _137 = ~ _136;
    assign _74 = _31 == _73;
    assign _31 = _16[23:20];
    assign _72 = _31 == _71;
    assign _75 = _72 | _74;
    assign _134 = _29 & _75;
    assign _138 = _134 & _137;
    assign _142 = _138 & _141;
    assign _151 = _142 ? _150 : _143;
    assign _181 = _151 == _180;
    assign _184 = _181 ? _183 : _182;
    assign _166 = _20 == _165;
    assign _167 = _123 & _166;
    always @(posedge clock) begin
        if (clear)
            _168 <= _164;
        else
            if (_167)
                _168 <= word;
    end
    assign _16 = _168;
    assign _27 = _16[31:24];
    assign _29 = _27 == _28;
    assign _179 = ~ _29;
    assign _186 = _179 ? _185 : _184;
    assign _187 = res_ready ? _186 : _178;
    assign _177 = _123 ? _176 : _175;
    assign _174 = _123 ? _173 : _172;
    assign _123 = word_valid & _122;
    assign _171 = _123 ? _170 : _169;
    always @* begin
        case (_20)
        0: _197 <= _171;
        1: _197 <= _174;
        2: _197 <= _177;
        3: _197 <= _187;
        4: _197 <= _193;
        5: _197 <= _194;
        6: _197 <= _195;
        default: _197 <= _196;
        endcase
    end
    assign _199 = recover ? _198 : _197;
    always @(posedge clock) begin
        if (clear)
            _202 <= _201;
        else
            _202 <= _199;
    end
    assign _20 = _202;
    assign _113 = _20 == _112;
    assign _116 = _113 | _115;
    assign _119 = _116 | _118;
    assign _122 = _119 | _121;

    /* aliases */

    /* output assignments */
    assign word_ready = _122;
    assign status_valid = _26;
    assign status = _102;
    assign status_word = _109;
    assign start = _105;
    assign fault = _23;
    assign state = _20;
    assign hdr_w0 = _16;
    assign hdr_w1 = _12;
    assign hdr_w2 = _8;

endmodule
