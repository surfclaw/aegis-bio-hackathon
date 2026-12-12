// Host model of the BIO environment for the P5.17 fuzz harness.
// NOT BaoChip execution evidence: FIFO, GPIO and counter behaviour are a
// host model. Time is virtual; the counter wraps at 2^30 (hardware width)
// unless cfg counter32 is set. RX/MISO waveforms are driven from fuzz input.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <setjmp.h>
#include <string.h>
#include "bio.h"

#define MAX_LOG 8192
#define FIFO_DEPTH 8

typedef struct {
    uint32_t now;              // virtual counter value (masked to width)
    uint32_t counter32;        // 1: wrap at 2^32, 0: wrap at 2^30
    uint32_t time_step;        // ticks added per counter/read call
    uint32_t pins;             // full 32-bit pin vector (host side)
    uint32_t out_mask;         // pins registered as outputs
    uint32_t gpio_mask;        // active gpio mask (set_gpio_mask)
    uint32_t auth_mask;        // authorized output pins (compile-time policy)
    uint32_t fin[4][FIFO_DEPTH]; int fin_len[4]; int fin_pos[4];
    uint32_t fout[4][256]; int fout_len[4];
    uint32_t rx_start;
    uint8_t  rx_bytes[64]; uint32_t rx_nbytes;
    uint32_t rx_bit_period;
    uint32_t rx_stop_bad;
    uint8_t  miso_bytes[64]; uint32_t miso_nbytes;
    uint32_t tr_time[MAX_LOG]; uint8_t tr_pin[MAX_LOG]; uint8_t tr_lvl[MAX_LOG];
    int tr_len;
    int quantum_count;
    int64_t op_budget;
    int violation;
    uint32_t violation_arg;
    jmp_buf endrun;
    int end_code;              // 1 idle, 2 fifo-empty, 3 op-budget, 4 violation
    int rx_pin, miso_pin, cancel_pin;
    uint32_t cancel_at, cancel_width;
} Sim;

static Sim S;

void sim_reset(void) { memset(&S, 0, sizeof S); S.op_budget = 4000000; S.time_step = 16; S.cancel_pin = -1; S.cancel_at = 0xFFFFFFFFu; }

void sim_cfg(uint32_t init_time, uint32_t counter32, uint32_t auth_mask,
             int rx_pin, int miso_pin, uint32_t time_step) {
    sim_reset();
    S.now = init_time; S.counter32 = counter32; S.auth_mask = auth_mask;
    S.rx_pin = rx_pin; S.miso_pin = miso_pin;
    if (time_step) S.time_step = time_step;
    if (rx_pin >= 0) S.pins |= (1u << rx_pin);   // UART idle high
}
void sim_feed_fifo(int bank, const uint32_t *words, int n) {
    if (n > FIFO_DEPTH) n = FIFO_DEPTH;
    memcpy(S.fin[bank], words, n * sizeof(uint32_t));
    S.fin_len[bank] = n; S.fin_pos[bank] = 0;
}
void sim_rx(uint32_t start_delay, const uint8_t *bytes, uint32_t nbytes,
            uint32_t bit_period, uint32_t stop_bad_mask) {
    S.rx_start = S.now + start_delay;
    if (nbytes > 64) nbytes = 64;
    memcpy(S.rx_bytes, bytes, nbytes);
    S.rx_nbytes = nbytes; S.rx_bit_period = bit_period ? bit_period : 1;
    S.rx_stop_bad = stop_bad_mask;
}
void sim_miso(const uint8_t *bytes, uint32_t nbytes) {
    if (nbytes > 64) nbytes = 64;
    memcpy(S.miso_bytes, bytes, nbytes); S.miso_nbytes = nbytes;
}
int sim_out_len(int bank) { return S.fout_len[bank]; }
uint32_t sim_out(int bank, int i) { return S.fout[bank][i]; }
int sim_tr_len(void) { return S.tr_len; }
void sim_tr(int i, uint32_t *t, int *pin, int *lvl) {
    *t = S.tr_time[i]; *pin = S.tr_pin[i]; *lvl = S.tr_lvl[i];
}
int sim_end_code(void) { return S.end_code; }
int sim_violation(void) { return S.violation; }
uint32_t sim_violation_arg(void) { return S.violation_arg; }
uint32_t sim_now(void) { return S.now; }

static void tick(uint32_t dt) {
    uint32_t m = S.counter32 ? 0xFFFFFFFFu : 0x3FFFFFFFu;
    S.now = (S.now + dt) & m;
}
static void budget(void) {
    if (--S.op_budget <= 0) { S.end_code = 3; longjmp(S.endrun, 1); }
}
static void drive(uint32_t mask, int lvl) {
    uint32_t eff = mask & S.gpio_mask;
    for (int p = 0; p < 30; p++) {
        if (eff & (1u << p)) {
            if ((S.auth_mask & (1u << p)) == 0) {   // invariant: authorized pins only
                S.violation = 1; S.violation_arg = p; S.end_code = 4;
                longjmp(S.endrun, 1);
            }
            int old = (S.pins >> p) & 1;
            if (old != lvl && S.tr_len < MAX_LOG) {
                S.tr_time[S.tr_len] = S.now; S.tr_pin[S.tr_len] = p;
                S.tr_lvl[S.tr_len] = lvl; S.tr_len++;
            }
            if (lvl) S.pins |= (1u << p); else S.pins &= ~(1u << p);
        }
    }
}

uint32_t pop_fifo0(void) { budget(); if (S.fin_pos[0] >= S.fin_len[0]) { S.end_code = 2; longjmp(S.endrun, 1);} return S.fin[0][S.fin_pos[0]++]; }
uint32_t pop_fifo1(void) { budget(); if (S.fin_pos[1] >= S.fin_len[1]) { S.end_code = 2; longjmp(S.endrun, 1);} return S.fin[1][S.fin_pos[1]++]; }
uint32_t pop_fifo2(void) { budget(); if (S.fin_pos[2] >= S.fin_len[2]) { S.end_code = 2; longjmp(S.endrun, 1);} return S.fin[2][S.fin_pos[2]++]; }
uint32_t pop_fifo3(void) { budget(); if (S.fin_pos[3] >= S.fin_len[3]) { S.end_code = 2; longjmp(S.endrun, 1);} return S.fin[3][S.fin_pos[3]++]; }

static void push(int bank, uint32_t w) {
    budget();
    if (S.fout_len[bank] < 256) S.fout[bank][S.fout_len[bank]++] = w;
}
void push_fifo0(uint32_t tx) { push(0, tx); }
void push_fifo1(uint32_t tx) { push(1, tx); }
void push_fifo2(uint32_t tx) { push(2, tx); }
void push_fifo3(uint32_t tx) { push(3, tx); }

void set_gpio_mask(uint32_t mask) { budget(); S.gpio_mask = mask; }
uint32_t get_gpio_mask(void) { budget(); return S.gpio_mask; }
void write_gpio_pins(uint32_t val) {
    budget();
    for (int p = 0; p < 30; p++) if (S.gpio_mask & (1u << p))
        drive(1u << p, (val >> p) & 1);
}
void set_gpio_pins(uint32_t val) { budget(); drive(val, 1); }
void clear_gpio_pins_n(uint32_t val_n) { budget(); drive(~val_n, 0); }
void set_output_pins(uint32_t val) { budget(); S.out_mask |= val; }
void set_input_pins(uint32_t val) { budget(); (void)val; }
void wait_quantum(void) {
    budget();
    tick(S.time_step);
    if (++S.quantum_count >= 8) { S.end_code = 1; longjmp(S.endrun, 1); }
}
uint32_t event_status(void) { budget(); return 0; }
void set_event_mask(uint32_t mask) { budget(); (void)mask; }
void set_event_bits(uint32_t mask) { budget(); (void)mask; }
void clear_event_bits(uint32_t mask) { budget(); (void)mask; }
uint32_t aclk_counter(void) { budget(); tick(S.time_step); return S.now; }

uint32_t read_gpio_pins(void) {
    budget();
    tick(S.time_step);
    uint32_t p = S.pins;
    if (S.rx_pin >= 0) {
        uint32_t lvl = 1;   // UART idle high
        if (S.rx_nbytes > 0 && S.now >= S.rx_start) {
            uint32_t bit = (S.now - S.rx_start) / S.rx_bit_period;
            uint32_t total_bits = S.rx_nbytes * 10;
            if (bit < total_bits) {
                uint32_t byte_i = bit / 10, pos = bit % 10;
                if (pos == 0) lvl = 0;                        // start bit
                else if (pos <= 8) lvl = (S.rx_bytes[byte_i] >> (pos - 1)) & 1;
                else lvl = (S.rx_stop_bad & (1u << byte_i)) ? 0 : 1;  // stop bit
            }
        }
        if (lvl) p |= (1u << S.rx_pin); else p &= ~(1u << S.rx_pin);
    }
    if (S.cancel_pin >= 0 && S.cancel_at != 0xFFFFFFFFu && S.now >= S.cancel_at && S.now - S.cancel_at < S.cancel_width)
        p |= (1u << S.cancel_pin);
    if (S.miso_pin >= 0 && S.miso_nbytes > 0) {
        uint32_t lvl = 0;
        if (S.now >= S.rx_start) {
            uint32_t bit = (S.now - S.rx_start) / S.rx_bit_period;
            uint32_t byte_i = bit / 8, pos = bit % 8;
            if (byte_i < S.miso_nbytes) lvl = (S.miso_bytes[byte_i] >> (7 - pos)) & 1;
        }
        if (lvl) p |= (1u << S.miso_pin); else p &= ~(1u << S.miso_pin);
    }
    return p;
}

// run one firmware entry under the end-of-run trampoline
void sim_cancel_at(uint32_t t) { S.cancel_at = t; S.cancel_width = 4000; }
void sim_set_cancel_pin(int pin) { S.cancel_pin = pin; }

int sim_run_fw(void (*entry)(void)) {
    if (setjmp(S.endrun) == 0) entry();
    return S.end_code;
}
