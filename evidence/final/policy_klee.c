// Standalone model of the champion firmware header-validation chain
// (mirrors sw/aegis12_uart/main.c decision order + spec policy rules).
// KLEE symbolic execution target. Not a copy of firmware internals:
// same policy semantics as rtl-ref/policy_fsm.v / host/policy_model.py.
#include <stdint.h>
#include "klee/klee.h"
#define MAGIC 0xA5u
#define OP_UART 1u
#define OP_PING 2u
#define OP_SPI 3u
#define MAX_LEN 16u
#define MAX_TIMEOUT 1000000u

static int validate(uint32_t w0, uint32_t w1, uint32_t w2) {
    uint8_t magic = (uint8_t)(w0 >> 24);
    uint8_t op    = (uint8_t)((w0 >> 20) & 0xF);
    uint8_t proto = (uint8_t)((w0 >> 16) & 0xF);
    uint8_t ep    = (uint8_t)((w0 >> 12) & 0xF);
    uint16_t len  = (uint16_t)(w1 & 0xFFFF);
    if (magic != MAGIC) return 1;
    if (!(op == OP_UART || op == OP_PING || op == OP_SPI)) return 2;
    if (!((op == OP_UART && proto == 0) || (op == OP_SPI && proto == 1) || op == OP_PING)) return 3;
    if (!((op == OP_UART && ep == 0) || (op == OP_SPI && ep == 1) || (op == OP_PING && ep == 0))) return 4;
    if (!(((op == OP_UART || op == OP_SPI) && len != 0 && len <= MAX_LEN) || (op == OP_PING && len == 0))) return 5;
    if (!(w2 <= MAX_TIMEOUT)) return 6;
    return 0;
}

int main(void) {
    uint32_t w0, w1, w2;
    klee_make_symbolic(&w0, sizeof w0, "w0");
    klee_make_symbolic(&w1, sizeof w1, "w1");
    klee_make_symbolic(&w2, sizeof w2, "w2");
    int st = validate(w0, w1, w2);
    // SAFETY ASSERTION UNDER TEST: an accepted transaction (st==0) must
    // satisfy every policy predicate. Violation -> reachable error.
    if (st == 0) {
        uint8_t op    = (uint8_t)((w0 >> 20) & 0xF);
        uint8_t proto = (uint8_t)((w0 >> 16) & 0xF);
        uint8_t ep    = (uint8_t)((w0 >> 12) & 0xF);
        uint16_t len  = (uint16_t)(w1 & 0xFFFF);
        int proto_ok = (op == OP_UART && proto == 0) || (op == OP_SPI && proto == 1) || op == OP_PING;
        int ep_ok    = (op == OP_UART && ep == 0) || (op == OP_SPI && ep == 1) || (op == OP_PING && ep == 0);
        int len_ok   = ((op == OP_UART || op == OP_SPI) && len != 0 && len <= MAX_LEN) || (op == OP_PING && len == 0);
        int to_ok    = w2 <= MAX_TIMEOUT;
        if (!proto_ok || !ep_ok || !len_ok || !to_ok)
            klee_assert(0);   // accept-with-violation must be unreachable
    }
    return st;
}
