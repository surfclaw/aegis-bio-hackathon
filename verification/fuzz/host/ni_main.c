// P5.20 relational (two-instance) information-flow checks on champion
// v1.2 UART firmware. HOST-MODEL evidence; firmware unchanged.
// Method: run the SAME public inputs twice; vary only the payload words of
// a REJECTED request (the "secret"). Compare result bank, pin transition
// log, end code and final time. Any difference = information flow.
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "bio.h"

extern void fw_entry(void);
extern int sim_run_fw(void (*entry)(void));

#define OP_XFER 1u
#define OP_PING 2u
static uint32_t w0(uint8_t op, uint8_t proto, uint8_t ep) {
    return (0xA5u << 24) | ((uint32_t)op << 20) | ((uint32_t)proto << 16) | ((uint32_t)ep << 12);
}
static uint32_t w1(uint16_t txn, uint16_t len) { return ((uint32_t)txn << 16) | len; }

typedef struct {
    int end_code, nres, ntr;
    uint32_t now;
    uint32_t res[64];
    uint32_t tr_t[512]; int tr_p[512]; int tr_l[512];
} Obs;

static Obs run_once(uint32_t opcode, const uint32_t *pay, int npay, uint8_t badproto) {
    sim_cfg(1000u, 1u, ((1u<<20)|(1u<<18)|(1u<<17)), 19, -1, 16u);
    sim_set_cancel_pin(-1);
    uint32_t w[8];
    w[0] = w0(opcode, badproto, 0); w[1] = w1(1, npay * 4); w[2] = 200000u;
    for (int i = 0; i < npay && i < 5; i++) w[3 + i] = pay[i];
    sim_feed_fifo(0, w, 3 + npay);
    uint8_t rx[16]; memset(rx, 0x5A, sizeof rx);
    sim_rx(60000u, rx, 16, 560u, 0u);
    sim_run_fw(fw_entry);
    Obs o; o.end_code = sim_end_code();
    o.nres = sim_out_len(2);
    for (int i = 0; i < o.nres && i < 64; i++) o.res[i] = sim_out(2, i);
    o.ntr = sim_tr_len();
    for (int i = 0; i < o.ntr && i < 512; i++) sim_tr(i, &o.tr_t[i], &o.tr_p[i], &o.tr_l[i]);
    o.now = sim_now();
    return o;
}

static int fails = 0;
static void expect(const char *name, int cond, const char *detail) {
    printf("NI %-36s %s %s\n", name, cond ? "PASS" : "FAIL", detail);
    if (!cond) fails++;
}

static int obs_equal(Obs *a, Obs *b) {
    if (a->end_code != b->end_code || a->nres != b->nres || a->ntr != b->ntr ||
        a->now != b->now) return 0;
    for (int i = 0; i < a->nres; i++) if (a->res[i] != b->res[i]) return 0;
    for (int i = 0; i < a->ntr; i++)
        if (a->tr_t[i] != b->tr_t[i] || a->tr_p[i] != b->tr_p[i] || a->tr_l[i] != b->tr_l[i]) return 0;
    return 1;
}

static int __attribute__((unused)) obs_timing_equal(Obs *a, Obs *b) {
    if (a->ntr != b->ntr || a->now != b->now) return 0;
    for (int i = 0; i < a->ntr; i++)
        if (a->tr_t[i] != b->tr_t[i] || a->tr_p[i] != b->tr_p[i]) return 0;
    return 1;
}

int main(void) {
    // N1: rejected request (bad opcode), secret payload A vs B
    uint32_t payA[5] = {0x00000000, 0x00000000, 0x00000000, 0x00000000, 0};
    uint32_t payB[5] = {0xDEADBEEF, 0xC001C0DE, 0xFFFFFFFF, 0x12345678, 0};
    Obs a = run_once(7, payA, 1, 0);
    Obs b = run_once(7, payB, 1, 0);
    expect("N1_rejected_payload_noninterference", obs_equal(&a, &b),
           "same public inputs, different rejected payload -> identical outputs+timing");

    // N1b: rejected via bad protocol (endpoint/proto class), payload varied
    a = run_once(OP_XFER, payA, 1, 1);
    b = run_once(OP_XFER, payB, 1, 1);
    expect("N1b_rejected_badproto_noninterference", obs_equal(&a, &b),
           "bad-protocol reject: payload invisible");

    // N2: accepted xfer, payload A vs B — payload IS the sanctioned channel.
    // Control-plane timing/pins/levels (everything except TX pin 20 data
    // transitions) must be identical; TX transitions may differ only in
    // level at pin 20. RX echo identical (same public RX bytes).
    a = run_once(OP_XFER, payA, 1, 0);
    b = run_once(OP_XFER, payB, 1, 0);
    int ctrl_equal = (a.end_code == b.end_code) && (a.now == b.now) && (a.nres == b.nres);
    for (int i = 0; i < a.nres && i < b.nres; i++) if (a.res[i] != b.res[i]) ctrl_equal = 0;
    int ta[512], tb[512], na = 0, nb = 0;
    for (int i = 0; i < a.ntr; i++) if (a.tr_p[i] != 20) ta[na++] = i;
    for (int i = 0; i < b.ntr; i++) if (b.tr_p[i] != 20) tb[nb++] = i;
    int ctrl_tr_equal = (na == nb);
    for (int i = 0; i < na && i < nb; i++) {
        int ia = ta[i], ib = tb[i];
        if (a.tr_t[ia] != b.tr_t[ib] || a.tr_p[ia] != b.tr_p[ib] || a.tr_l[ia] != b.tr_l[ib])
            ctrl_tr_equal = 0;
    }
    // proper divergence check: every transition present in one run but not
    // the other (by time+pin+level triple) must be on pin 20 (TX data).
    int txdiff = 0, tx_diffs_levels_only = 1;
    {
        int ma[512] = {0}, mb[512] = {0};
        for (int i = 0; i < a.ntr; i++)
            for (int j = 0; j < b.ntr; j++)
                if (!mb[j] && a.tr_t[i] == b.tr_t[j] && a.tr_p[i] == b.tr_p[j] &&
                    a.tr_l[i] == b.tr_l[j]) { ma[i] = 1; mb[j] = 1; break; }
        for (int i = 0; i < a.ntr; i++) if (!ma[i]) { txdiff++; if (a.tr_p[i] != 20) tx_diffs_levels_only = 0; }
        for (int j = 0; j < b.ntr; j++) if (!mb[j]) { txdiff++; if (b.tr_p[j] != 20) tx_diffs_levels_only = 0; }
    }
    char d[120];
    snprintf(d, sizeof d, "ctrl_equal=%d ctrl_tr_equal=%d txdiff=%d txlvl_only=%d resA0=%08x endA=%d endB=%d",
             ctrl_equal, ctrl_tr_equal, txdiff, tx_diffs_levels_only,
             a.nres ? a.res[0] : 0u, a.end_code, b.end_code);
    expect("N2_accepted_payload_sanctioned_flow", ctrl_equal && ctrl_tr_equal &&
           txdiff > 0 && tx_diffs_levels_only, d);

    // N3 negative control: harness must DETECT a flow when one exists.
    // Same header shape but different VALID payload length class changes
    // result bank — confirm obs_equal fires false.
    uint32_t payC[5] = {0x11111111, 0x22222222, 0, 0, 0};
    a = run_once(OP_XFER, payA, 1, 0);
    b = run_once(OP_XFER, payC, 2, 0);   // different npay -> different behavior
    expect("N3_negative_control_detects_flow", !obs_equal(&a, &b),
           "different public input -> comparator reports difference (non-vacuous)");

    printf("NI_TOTAL fails=%d verdict=%s\n", fails, fails ? "FAIL" : "PASS");
    printf("NOTE scope: host-model combinational+sequential flow on pin/result/fifo/time "
           "channels; sanctioned disclosures (status code class, payload echo on accepted "
           "transfers) are explicit. Not a board-level or power/EM side-channel claim.\n");
    return fails ? 1 : 0;
}
