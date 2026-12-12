// P5.18 boundary/fault scenarios for champion v1.2 UART firmware.
// HOST-MODEL evidence: firmware compiled for x86 host against a software
// model of the BIO environment. NOT BaoChip execution. Firmware unchanged.
// Result-bank layout per transaction: ping/reject -> 1 status word;
// xfer -> npay payload-echo words then 1 status word (status last).
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "bio.h"

extern void fw_entry(void);
extern int sim_run_fw(void (*entry)(void));

#define MAGIC 0xA5u
#define OP_XFER 1u
#define OP_PING 2u

static uint32_t w0(uint8_t op, uint8_t proto, uint8_t ep) {
    return (MAGIC << 24) | ((uint32_t)op << 20) | ((uint32_t)proto << 16) | ((uint32_t)ep << 12);
}
static uint32_t w1(uint16_t txn, uint16_t len) { return ((uint32_t)txn << 16) | len; }

static void cfg(void) {
    sim_cfg(1000u, 1u, ((1u<<20)|(1u<<18)|(1u<<17)), 19, -1, 16u);
    sim_set_cancel_pin(29);
}

static int fails = 0;
static void expect(const char *name, int cond, const char *detail) {
    printf("SCEN %-34s %s %s\n", name, cond ? "PASS" : "FAIL", detail);
    if (!cond) fails++;
}

static int nresults(void) { return sim_out_len(2); }
static uint32_t result(int i) { return sim_out(2, i); }
static int status_of(uint32_t sw) { return (sw >> 8) & 0xFF; }

// R1: bad magic -> exactly one ERR_BAD_MAGIC push, DON asserted, firmware
// halts reads (fail-closed). Harness ends idle-spin at end_code 1.
static void r1_bad_magic_fail_closed(void) {
    cfg();
    uint32_t w[3] = { w0(OP_XFER,0,0) ^ (0xFFu<<24), w1(1,4), 5000u };
    sim_feed_fifo(0, w, 3);
    int rc = sim_run_fw(fw_entry);
    char d[96];
    snprintf(d, sizeof d, "end=%d results=%d st=%d viol=%d", rc, nresults(),
             nresults() ? status_of(result(0)) : -1, sim_violation());
    expect("R1_bad_magic_fail_closed", rc == 1 && nresults() == 1 &&
           status_of(result(0)) == 1 && sim_violation() == 0, d);
}

// R1b: bad opcode -> reject + continue; following valid ping accepted.
static void r1b_reject_then_valid(void) {
    cfg();
    uint32_t w[6] = {
        w0(7,0,0), w1(2,4), 5000u,
        w0(OP_PING,0,0), w1(9,0), 1000u
    };
    sim_feed_fifo(0, w, 6);
    int rc = sim_run_fw(fw_entry);
    char d[96];
    snprintf(d, sizeof d, "end=%d results=%d st0=%d st1=%d viol=%d",
             rc, nresults(), status_of(result(0)),
             nresults() > 1 ? status_of(result(1)) : -1, sim_violation());
    expect("R1b_reject_then_ping_accepted", rc == 2 && nresults() == 2 &&
           status_of(result(0)) == 2 && status_of(result(1)) == 0 &&
           sim_violation() == 0, d);
}

// R2: in-fifo exactly at depth 8: ping + xfer(len8 -> 2 payload words).
static void r2_fifo_depth_exact(void) {
    cfg();
    uint32_t w[8] = {
        w0(OP_PING,0,0), w1(3,0), 1000u,
        w0(OP_XFER,0,0), w1(4,8), 200000u,
        0x44332211u, 0x88776655u
    };
    sim_feed_fifo(0, w, 8);
    uint8_t rx[8] = {0xA1,0xA2,0xA3,0xA4,0xA5,0xA6,0xA7,0xA8};
    sim_rx(60000u, rx, 8, 560u, 0u);
    int rc = sim_run_fw(fw_entry);
    char d[128];
    // results: ping status, echo0, echo1, xfer status
    snprintf(d, sizeof d, "end=%d results=%d ping_st=%d xfer_st=%d echo0=%08x viol=%d",
             rc, nresults(), status_of(result(0)),
             nresults() > 3 ? status_of(result(3)) : -1,
             nresults() > 1 ? (unsigned)result(1) : 0u, sim_violation());
    expect("R2_fifo_depth8_two_txns", nresults() == 4 &&
           status_of(result(0)) == 0 &&
           status_of(result(3)) == 0 && result(1) == 0xA4A3A2A1u &&
           sim_violation() == 0, d);
}

// R4: cancel pulse during TX of first byte -> ERR_CANCELLED(10), bytes_done
// partial, pins authorized only.
static void r4_cancel_during_transfer(void) {
    cfg();
    uint32_t w[5] = {
        w0(OP_XFER,0,0), w1(5,4), 200000u, 0x11111111u
    };
    sim_feed_fifo(0, w, 5);
    uint8_t rx[4] = {1,2,3,4};
    sim_rx(200000u, rx, 4, 560u, 0u);
    sim_cancel_at(3000u);
    int rc = sim_run_fw(fw_entry);
    char d[96];
    int st = nresults() > 1 ? status_of(result(1)) : -1;
    snprintf(d, sizeof d, "end=%d results=%d xfer_st=%d done=%d viol=%d",
             rc, nresults(), st,
             nresults() > 1 ? (int)(result(1) & 0xFF) : -1, sim_violation());
    expect("R4_cancel_during_transfer", nresults() == 2 && st == 10 &&
           sim_violation() == 0, d);
}

// R5: cancel pulse fully elapsed before firmware runs -> ping accepted.
// (Design note: v1.2 ping is atomic and does not consult cancel; cancel
// semantics cover transfers. Recorded, not a defect claim.)
static void r5_cancel_pulse_then_accept(void) {
    cfg();
    uint32_t w[3] = { w0(OP_PING,0,0), w1(6,0), 100000u };
    sim_feed_fifo(0, w, 3);
    sim_cancel_at(1200u);
    int rc = sim_run_fw(fw_entry);
    char d[96];
    snprintf(d, sizeof d, "end=%d results=%d st=%d viol=%d",
             rc, nresults(), nresults() ? status_of(result(0)) : -1,
             sim_violation());
    expect("R5_cancel_pulse_then_accept", rc == 2 && nresults() == 1 &&
           status_of(result(0)) == 0 && sim_violation() == 0, d);
}

// S1: rx timeout inside a transfer, then a "restart" (fresh harness state)
// processes a valid ping cleanly. Approximation of reset/recovery at host
// level; real reset/recovery evidence is judge-demo sentinel S3/S4 in the
// BIO simulator.
static void s1_timeout_then_restart(void) {
    cfg();
    uint32_t w[7] = {
        w0(OP_XFER,0,0), w1(7,16), 9000u,
        0xAAAAAAAA,0xBBBBBBBB,0xCCCCCCCC,0xDDDDDDDD
    };
    sim_feed_fifo(0, w, 7);
    int rc1 = sim_run_fw(fw_entry);   // no RX data -> RX timeout path
    int st1 = nresults() > 4 ? status_of(result(4)) : -1;
    sim_reset(); cfg();
    uint32_t w2[3] = { w0(OP_PING,0,0), w1(8,0), 1000u };
    sim_feed_fifo(0, w2, 3);
    int rc2 = sim_run_fw(fw_entry);
    char d[96];
    snprintf(d, sizeof d, "rc1=%d xfer_st=%d rc2=%d ping_st=%d viol=%d",
             rc1, st1, rc2,
             nresults() ? status_of(result(0)) : -1, sim_violation());
    expect("S1_rxtimeout_then_restart", st1 == 7 &&
           status_of(result(0)) == 0 && sim_violation() == 0, d);
}

int main(void) {
    r1_bad_magic_fail_closed();
    r1b_reject_then_valid();
    r2_fifo_depth_exact();
    r4_cancel_during_transfer();
    r5_cancel_pulse_then_accept();
    s1_timeout_then_restart();
    printf("SCEN_TOTAL fails=%d verdict=%s\n", fails, fails ? "FAIL" : "PASS");
    printf("NOTE: out-fifo saturation (256 entries) unreachable in one harness run; "
           "in-fifo overflow truncation is a host-model artifact. Backpressure evidence: "
           "judge-demo sentinel S3/S4 in bio-sim. Stalled clock / multi-wrap / multicore "
           "isolation: existing RTL+bio-sim evidence, not rerun here.\n");
    return fails ? 1 : 0;
}
