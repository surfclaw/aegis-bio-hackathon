module m(input [31:0] w0, input [31:0] w1, input [31:0] w2,
  output [7:0] g_status, output [7:0] h_status, output g_pin, output h_pin, output [6:0] diff);
  wire g_vl,h_vl,g_vt,h_vt,g_vp,h_vp,g_ve,h_ve,g_vc,h_vc;
  policy_fsm g(.w0(w0),.w1(w1),.w2(w2),.status(g_status),.pin_en(g_pin),.viol_len(g_vl),.viol_timeout(g_vt),.viol_proto(g_vp),.viol_endpoint(g_ve),.viol_code(g_vc));
  aegis_policy h(.w0(w0),.w1(w1),.w2(w2),.status(h_status),.pin_en(h_pin),.viol_len(h_vl),.viol_timeout(h_vt),.viol_proto(h_vp),.viol_endpoint(h_ve),.viol_code(h_vc));
  assign diff = {(g_status!=h_status),(g_pin!=h_pin),(g_vl!=h_vl),(g_vt!=h_vt),(g_vp!=h_vp),(g_ve!=h_ve),(g_vc!=h_vc)};
endmodule
