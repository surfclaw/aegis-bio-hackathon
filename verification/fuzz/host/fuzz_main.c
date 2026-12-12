// P5.17 fuzz driver for AEGIS-BIO firmware host harness.
// Structured random generation + independent policy oracle + invariant checks.
// HOST MODEL evidence only — not BaoChip execution. Compile the firmware
// main.c with -Dmain=fw_entry and link with bio_host.c.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <setjmp.h>
#include <time.h>
#include "bio.h"
#include "aegis_regs.h"

extern void fw_entry(void);

// ---- PRNG ----
static uint64_t rng;
static uint64_t xr(void) {
    rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17; return rng;
}
static uint32_t r32(void) { return (uint32_t)(xr() >> 32); }
static uint32_t pick(const uint32_t *tab, int n, uint32_t weight_random_pct) {
    if (r32() % 100 < weight_random_pct) return r32();
    return tab[r32() % n];
}

// ---- variant config (set by -DVARIANT_*) ----
#ifndef VAR_RESULT_BANK
#define VAR_RESULT_BANK 0
#endif
#ifndef VAR_RX_PIN
#define VAR_RX_PIN 19
#endif
#ifndef VAR_TX_PIN
#define VAR_TX_PIN 20
#endif
#ifndef VAR_RDY_PIN
#define VAR_RDY_PIN 18
#endif
#ifndef VAR_AUTH_MASK
#define VAR_AUTH_MASK ((1u<<20)|(1u<<18)|(1u<<17))   // uart default
#endif
#ifndef VAR_OP_XFER
#define VAR_OP_XFER 1
#endif
#ifndef VAR_CANCEL_PIN
#define VAR_CANCEL_PIN -1
#endif
#ifndef VAR_REQ_BANK
#define VAR_REQ_BANK 0
#endif

#ifndef AEGIS_PIN_UART_CANCEL
#define AEGIS_PIN_UART_CANCEL 16u
#endif

// invariants
#define INV_PINAUTH 1
#define INV_REJECT_TX 2     // rejected request produced UART/SPI data activity
#define INV_REJECT_RDY 3    // rejected request raised READY
#define INV_REJECT_PUSH 4   // rejected request pushed != 1 result word
#define INV_ACCEPT_STATUS 5 // accepted: malformed final status
#define INV_ACCEPT_PAYLOAD 6// accepted: wrong payload word count
#define INV_ORACLE 7        // status code contradicts spec oracle
#define INV_HANG_REJECT 8   // rejection path consumed the whole op budget
#define INV_TXNID 9

static int64_t iter_count, viol_total, n_accept, n_reject, n_end[8], n_txactive;
static uint64_t viol_sig[64];      // unique counters per invariant id
static int viol_seen[64];

// decoded fuzz parameters (for repro printing)
typedef struct {
    uint32_t init_time, counter32, time_step;
    uint32_t w0, w1, w2;
    uint32_t payload[8]; int npayload;
    uint32_t rx_start_delay, rx_bit_period, rx_stop_bad, rx_nbytes, cancel_at;
    uint8_t rx_bytes[64];
    uint8_t miso[64]; uint32_t miso_nbytes;
} Params;

static void print_params(const Params *p, int inv, const char *extra) {
    printf("VIOLATION inv=%d it=%lld seed_extra=%s init=%08x c32=%u step=%u w0=%08x w1=%08x w2=%08x npay=%d rxd=%u rxbp=%u rxstop=%08x rxn=%u\n",
           inv, (long long)iter_count, extra, p->init_time, p->counter32, p->time_step,
           p->w0, p->w1, p->w2, p->npayload, p->rx_start_delay, p->rx_bit_period,
           p->rx_stop_bad, p->rx_nbytes);
}

static void note_violation(const Params *p, int inv, const char *extra) {
    viol_total++;
    if (!viol_seen[inv]) { viol_seen[inv] = 1; viol_sig[inv] = 1; print_params(p, inv, extra); }
    else viol_sig[inv]++;
}

// independent oracle: expected rejection status per spec/transaction_spec.json
// (transcribed; same rules as host model and RTL policy FSM)
static uint32_t oracle_status(uint32_t w0, uint32_t w1, uint32_t w2, int is_v12) {
    uint32_t op = (w0 >> 20) & 0xFu, proto = (w0 >> 16) & 0xFu, ep = (w0 >> 12) & 0xFu;
    uint32_t len = w1 & 0xFFFFu, timeout = w2;
    if ((w0 >> 24) != AEGIS_MAGIC) return AEGIS_ST_ERR_BAD_MAGIC;
#ifdef VAR_OP_SPI
    if (op != AEGIS_OP_SPI_XFER && op != AEGIS_OP_PING) return AEGIS_ST_ERR_BAD_OPCODE;
    if (op == AEGIS_OP_SPI_XFER && proto != AEGIS_PROTO_SPI) return AEGIS_ST_ERR_BAD_PROTOCOL;
    if (op == AEGIS_OP_SPI_XFER && ep != AEGIS_ENDPOINT_SPI) return AEGIS_ST_ERR_BAD_ENDPOINT;
    if (op == AEGIS_OP_PING && ep != AEGIS_ENDPOINT) return AEGIS_ST_ERR_BAD_ENDPOINT;
#else
    if (op != VAR_OP_XFER && op != AEGIS_OP_PING) return AEGIS_ST_ERR_BAD_OPCODE;
    if (op == VAR_OP_XFER && proto != AEGIS_PROTO_UART) return AEGIS_ST_ERR_BAD_PROTOCOL;
    if (ep != AEGIS_ENDPOINT) return AEGIS_ST_ERR_BAD_ENDPOINT;
#endif
    if (op == VAR_OP_XFER && (len == 0u || len > AEGIS_MAX_LEN)) return AEGIS_ST_ERR_BAD_LENGTH;
#ifdef VAR_OP_SPI
    if (op == AEGIS_OP_SPI_XFER && (len == 0u || len > AEGIS_MAX_LEN)) return AEGIS_ST_ERR_BAD_LENGTH;
#endif
    if (op == AEGIS_OP_PING && len != 0u) return AEGIS_ST_ERR_BAD_LENGTH;
    if (timeout > AEGIS_MAX_TIMEOUT_QUANTA) return AEGIS_ST_ERR_BAD_TIMEOUT;
    (void)is_v12;
    return AEGIS_ST_OK;
}

static void gen_params(Params *p) {
    int valid_first = (int)(xr() % 100) < 45;
    static const uint32_t inits[] = {0u, 1000u, 0x3FFFF000u, 0x3FFFFFB8u, 0x3FFFFFFFu,
                                     0x3FFFFFF0u, 0xFFFFF000u, 0xFFFFFFF0u};
    static const uint32_t lens[] = {0u, 1u, 4u, 15u, 16u, 17u, 255u, 65535u};
    static const uint32_t tos[] = {0u, 1u, 5600u, 999999u, 1000000u, 1000001u, 0x1FFFFFFFu, 0x20000000u, 0xFFFFFFFFu};
    static const uint32_t ops[] = {0u, 1u, 2u, 3u, 4u, 15u};
    static const uint32_t protos[] = {0u, 1u, 2u, 15u};
    static const uint32_t eps[] = {0u, 1u, 2u, 15u};
    static const uint32_t steps[] = {1u, 4u, 16u, 64u, 140u, 280u};
    static const uint32_t bps[] = {560u, 540u, 580u, 2240u, 1120u};

    p->init_time = pick(inits, 8, 25);
    p->counter32 = 1;   // bio-sim counter is free-running 32-bit (simulator truth); the 30-bit wrap belongs to the RTL gate cores
    p->time_step = pick(steps, 6, 0);
    uint32_t magic, opv, protov, epv, lenv, tov;
    if (valid_first) {
#ifdef VAR_OP_SPI
        magic = AEGIS_MAGIC; opv = AEGIS_OP_SPI_XFER; protov = AEGIS_PROTO_SPI; epv = AEGIS_ENDPOINT_SPI;
#else
        magic = AEGIS_MAGIC; opv = VAR_OP_XFER; protov = AEGIS_PROTO_UART; epv = AEGIS_ENDPOINT;
#endif
        lenv = 1u + r32() % 16u; tov = 5600u + r32() % 900000u;
        switch (xr() % 6) {   // corrupt exactly one field half the time
        case 0: if (xr()%2) magic = r32() & 0xFFu; break;
        case 1: if (xr()%2) opv = pick(ops, 6, 20); break;
        case 2: if (xr()%2) lenv = pick(lens, 8, 20); break;
        case 3: if (xr()%2) tov = pick(tos, 9, 30); break;
        case 4: if (xr()%2) epv = pick(eps, 4, 20); break;
        case 5: if (xr()%2) protov = pick(protos, 4, 20); break;
        }
    } else {
        magic = (r32() % 100 < 70) ? AEGIS_MAGIC : (r32() % 256);
        opv = pick(ops, 6, 20); protov = pick(protos, 4, 20); epv = pick(eps, 4, 20);
        lenv = pick(lens, 8, 20); tov = pick(tos, 9, 30);
    }
    p->w0 = (magic << 24) | (opv << 20) | (protov << 16) | (epv << 12) | (r32() & 0xFFFu);
    p->w1 = ((r32() & 0xFFFFu) << 16) | lenv;
    p->w2 = tov;
    uint32_t len = p->w1 & 0xFFFFu;
    uint32_t op0 = (uint32_t)((xr() % 32)); (void)op0;
    int spec_xfer = ((p->w0 >> 24) == AEGIS_MAGIC) && len >= 1 && len <= AEGIS_MAX_LEN &&
        (((p->w0 >> 20) & 0xFu) == 1u || ((p->w0 >> 20) & 0xFu) == 3u);
    p->npayload = spec_xfer ? (int)((len + 3) >> 2) : 0;
    for (int i = 0; i < p->npayload && i < 8; i++) p->payload[i] = r32();
    // RX behaviour
    static const uint32_t delays[] = {0u, 280u, 560u, 5600u, 56000u, 0xFFFFFFFFu};
    p->rx_start_delay = pick(delays, 6, 20);
    p->rx_bit_period = pick(bps, 5, 10);
    p->rx_stop_bad = (r32() % 8 == 0) ? (r32() & 0xFFFFu) : 0u;
    p->rx_nbytes = (len <= 64) ? len : 16;
    for (uint32_t i = 0; i < p->rx_nbytes && i < 64; i++) p->rx_bytes[i] = (uint8_t)r32();
    p->miso_nbytes = p->rx_nbytes;
    for (uint32_t i = 0; i < p->miso_nbytes && i < 64; i++) p->miso[i] = (uint8_t)r32();
    static const uint32_t cancels[] = {0xFFFFFFFFu, 0xFFFFFFFFu, 20000u, 60000u, 120000u};
    p->cancel_at = pick(cancels, 5, 5);
}

static void run_one(const Params *p) {
    sim_cfg(p->init_time, p->counter32, VAR_AUTH_MASK, VAR_RX_PIN, -1, p->time_step);
    sim_set_cancel_pin(VAR_CANCEL_PIN);
    uint32_t words[8];
    words[0] = p->w0; words[1] = p->w1; words[2] = p->w2;
    for (int i = 0; i < p->npayload && i + 3 < 8; i++) words[3 + i] = p->payload[i];
    sim_feed_fifo(VAR_REQ_BANK, words, 3 + p->npayload);
    sim_rx(p->rx_start_delay, p->rx_bytes, p->rx_nbytes, p->rx_bit_period, p->rx_stop_bad);
    sim_miso(p->miso, p->miso_nbytes);
    sim_cancel_at(p->cancel_at);

    extern int sim_run_fw(void (*entry)(void));   // helper in bio_host glue below
    sim_run_fw(fw_entry);

    uint32_t oracle = oracle_status(p->w0, p->w1, p->w2, 1);
    int endc = sim_end_code();
    if (endc >= 0 && endc < 8) n_end[endc]++;
    if (oracle != AEGIS_ST_OK) n_reject++; else n_accept++;
    { int txf=0; for (int i=0;i<sim_tr_len();i++){uint32_t t;int pin,lvl;sim_tr(i,&t,&pin,&lvl); if(pin==VAR_TX_PIN&&lvl==0)txf++;} if(txf>0)n_txactive++; }
    int rb = VAR_RESULT_BANK;
    int nout = sim_out_len(rb);

    if (getenv("FUZZ_DEBUG") && iter_count < 5)
        printf("DBG it=%lld oracle=%u nout=%d endc=%d viol=%d pin=%u\n", (long long)iter_count, oracle, nout, endc, sim_violation(), sim_violation_arg());
    if (sim_violation()) note_violation(p, INV_PINAUTH, "pin");
    if (oracle != AEGIS_ST_OK) {
        // rejected: exactly one result word, no TX data phase, READY never rises
        if (nout != 1) note_violation(p, INV_REJECT_PUSH, "pushcount");
        int tx_fall = 0, rdy_rose = 0;
        for (int i = 0; i < sim_tr_len(); i++) {
            uint32_t t; int pin, lvl; sim_tr(i, &t, &pin, &lvl);
            if (pin == VAR_TX_PIN && lvl == 0) tx_fall++;   // TX idle-high; data starts low
            if (pin == VAR_RDY_PIN && lvl == 1) rdy_rose++;
        }
        if (tx_fall > 0) note_violation(p, INV_REJECT_TX, "txactive");
        if (rdy_rose > 0) note_violation(p, INV_REJECT_RDY, "rdy");
        if (endc == 3) note_violation(p, INV_HANG_REJECT, "budget");
        if (nout >= 1) {
            uint32_t st = sim_out(rb, 0);
            uint32_t code = (st >> 8) & 0xFFu;
            if (code != oracle) note_violation(p, INV_ORACLE, "code");
            uint32_t txn = st >> 16;
            if (txn != (p->w1 >> 16)) note_violation(p, INV_TXNID, "txn");
        }
    } else {
        // accepted ping or xfer
        uint32_t len = p->w1 & 0xFFFFu;
        if (nout >= 1) {
            uint32_t st = sim_out(rb, nout - 1);
            uint32_t txn = st >> 16;
            uint32_t code = (st >> 8) & 0xFFu;
            uint32_t bytes_done = st & 0xFFu;
            if (txn != (p->w1 >> 16)) note_violation(p, INV_TXNID, "txn");
            if (code != AEGIS_ST_OK && code != AEGIS_ST_ERR_RX_TIMEOUT &&
                code != AEGIS_ST_ERR_FRAMING && code != 10u)
                note_violation(p, INV_ACCEPT_STATUS, "code");
            if (bytes_done > len && len <= 255) note_violation(p, INV_ACCEPT_STATUS, "bytesdone");
            if ((p->w0 >> 20 & 0xFu) != AEGIS_OP_PING && len <= 64) {
                uint32_t expect = ((len + 3u) >> 2) + 1u;   // payload words + status
                if ((uint32_t)nout != expect) note_violation(p, INV_ACCEPT_PAYLOAD, "npay");
            }
        } else note_violation(p, INV_ACCEPT_STATUS, "noout");
    }
}

int main(int argc, char **argv) {
    int64_t n = 200000; uint64_t seed = 0xAE615B10;
    const char *infile = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--n") && i + 1 < argc) n = atoll(argv[++i]);
        else if (!strcmp(argv[i], "--seed") && i + 1 < argc) seed = strtoull(argv[++i], 0, 0);
        else if (!strcmp(argv[i], "--file") && i + 1 < argc) infile = argv[++i];
    }
    rng = seed ? seed : 1;
    int64_t t0 = time(NULL);
    if (infile) {
        // AFL file-input mode: bytes decode deterministically into Params
        FILE *f = fopen(infile, "rb");
        if (!f) return 2;
        uint8_t buf[512]; size_t got = fread(buf, 1, sizeof buf, f); fclose(f);
        rng = 0x9e3779b97f4a7c15ull;
        for (size_t i = 0; i < got; i++) rng = rng * 1099511628211ull + buf[i];
        Params p; memset(&p, 0, sizeof p);
        gen_params(&p);
        run_one(&p);
        return viol_total ? 1 : 0;
    }
    for (iter_count = 0; iter_count < n; iter_count++) {
        Params p; memset(&p, 0, sizeof p);
        gen_params(&p);
        run_one(&p);
    }
    int64_t dt = time(NULL) - t0;
    printf("FUZZ_SUMMARY n=%lld seed=%llu wall=%llds violations_total=%lld unique_kinds=",
           (long long)n, (unsigned long long)seed, (long long)dt, (long long)viol_total);
    int kinds = 0; for (int i = 0; i < 64; i++) if (viol_seen[i]) kinds++;
    printf("%d\naccept=%lld reject=%lld txactive=%lld end0=%lld end1=%lld end2=%lld end3=%lld end4=%lld\n", kinds,(long long)n_accept,(long long)n_reject,(long long)n_txactive,(long long)n_end[0],(long long)n_end[1],(long long)n_end[2],(long long)n_end[3],(long long)n_end[4]);
    for (int i = 0; i < 64; i++) if (viol_seen[i])
        printf("  inv=%d count=%llu\n", i, (unsigned long long)viol_sig[i]);
    return 0;
}
