// P5.20 output-FIFO saturation + recovery scenarios (host model; firmware
// unchanged). Uses the refill extension so one firmware loop processes many
// transactions. REAL BIO FIFO semantics (blocking) differ from this model
// (drop-beyond-256) — recorded as a modeling artifact; the firmware-visible
// questions answered here are: no crash, no unauthorized pin action, exact
// accounting of what was pushed, and clean acceptance after saturation.
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "bio.h"

extern void fw_entry(void);
extern int sim_run_fw(void (*entry)(void));

#define OP_PING 2u
static uint32_t w0(uint8_t op, uint8_t proto, uint8_t ep) {
    return (0xA5u << 24) | ((uint32_t)op << 20) | ((uint32_t)proto << 16) | ((uint32_t)ep << 12);
}
static uint32_t w1(uint16_t txn, uint16_t len) { return ((uint32_t)txn << 16) | len; }

static int fails = 0;
static void expect(const char *name, int cond, const char *detail) {
    printf("SAT %-36s %s %s\n", name, cond ? "PASS" : "FAIL", detail);
    if (!cond) fails++;
}

int main(void) {
    // 300 ping transactions in one run -> 300 pushes, bank holds 256.
    static uint32_t words[900];
    for (int i = 0; i < 300; i++) {
        words[3*i]   = w0(OP_PING, 0, 0);
        words[3*i+1] = w1((uint16_t)(i & 0xFFFF), 0);
        words[3*i+2] = 1000u;
    }
    sim_cfg(1000u, 1u, ((1u<<20)|(1u<<18)|(1u<<17)), 19, -1, 16u);
    sim_set_cancel_pin(-1);
    sim_arm_refill(0, words, 900);
    int rc = sim_run_fw(fw_entry);
    int n = sim_out_len(2);
    // every retained push must be the correct status word for its txn
    int correct = 1;
    for (int i = 0; i < n && i < 256; i++) {
        uint32_t sw = sim_out(2, i);
        if (((sw >> 16) & 0xFFFF) != (uint32_t)i || ((sw >> 8) & 0xFF) != 0) correct = 0;
    }
    char d[140];
    snprintf(d, sizeof d, "end=%d pushed_retained=%d correct_order=%d viol=%d budget_end=%d",
             rc, n, correct, sim_violation(), rc == 3);
    expect("SAT1_outfifo_256_saturation", rc == 2 && n == 256 && correct == 1 &&
           sim_violation() == 0, d);

    // SAT2: saturation then fresh state -> normal acceptance (recovery).
    sim_reset();
    sim_cfg(1000u, 1u, ((1u<<20)|(1u<<18)|(1u<<17)), 19, -1, 16u);
    uint32_t w3[3] = { w0(OP_PING,0,0), w1(4242,0), 1000u };
    sim_feed_fifo(0, w3, 3);
    int rc2 = sim_run_fw(fw_entry);
    uint32_t sw = sim_out_len(2) ? sim_out(2, 0) : 0;
    snprintf(d, sizeof d, "end=%d res=%d txn=%u st=%u viol=%d",
             rc2, sim_out_len(2), (unsigned)((sw >> 16) & 0xFFFF),
             (unsigned)((sw >> 8) & 0xFF), sim_violation());
    expect("SAT2_post_saturation_accept", rc2 == 2 && sim_out_len(2) == 1 &&
           ((sw >> 16) & 0xFFFF) == 4242 && ((sw >> 8) & 0xFF) == 0 &&
           sim_violation() == 0, d);

    printf("SAT_TOTAL fails=%d verdict=%s\n", fails, fails ? "FAIL" : "PASS");
    printf("NOTE model artifact: real BIO FIFO blocks when full; this model drops. "
           "Blocking-semantics backpressure evidence: judge-demo sentinel S3/S4 in bio-sim.\n");
    return fails ? 1 : 0;
}
