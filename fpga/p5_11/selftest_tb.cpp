// Runs the self-test wrapper until done_o and prints what it observed.
#include "Vaegis_gate_selftest.h"
#include "Vaegis_gate_selftest___024root.h"
#include <cstdio>
int main(int argc, char** argv) {
  Verilated::commandArgs(argc, argv);
  Vaegis_gate_selftest t;
  t.clk_i = 0; t.rst_ni = 0;
  long cyc = 0;
  for (; cyc < 200000 && !t.done_o; cyc++) {
    if (cyc == 5) t.rst_ni = 1;
    t.clk_i = 1; t.eval(); t.clk_i = 0; t.eval();
  }
  auto* r = t.rootp;
  printf("SELFTEST cycles=%ld done=%d pass=%d fail=%d sig=%016llx counts=%02x%02x%02x timed_out=%d\n",
         cyc, t.done_o, t.pass_o, t.fail_o, (unsigned long long)r->aegis_gate_selftest__DOT__sig,
         r->aegis_gate_selftest__DOT__n_fault, r->aegis_gate_selftest__DOT__n_res,
         r->aegis_gate_selftest__DOT__n_grant, r->aegis_gate_selftest__DOT__timed_out);
  return 0;
}
