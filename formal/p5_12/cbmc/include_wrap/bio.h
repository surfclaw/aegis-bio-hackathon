/* Copy of formal/p5_11/cbmc/include/bio.h with a different TIME_WRAP30 clock model (marked P5.12). */
/* CBMC environment model of the BIO core interface (replaces sw/include/bio.h
 * for verification only; the firmware source is compiled unchanged).
 *
 * The model also carries an independent monitor of the transaction contract,
 * written from spec/transaction_spec.json, not from the firmware.
 *
 * Environment assumptions (all explicit):
 *  E1  Request-bank words are arbitrary 32-bit values.
 *  E2  Input pins are arbitrary on every read, except E4.
 *  E3  TIME_IDEAL: the clock value is a monotone 32-bit count that advances
 *      by 2^21..2^22 per read, so every wait ends after one or two reads and
 *      the 30-bit wrap of the real counter is NOT modelled.
 *      TIME_WRAP30: the real register, 30 bits, wrapping.
 *  E4  Before a transfer starts the firmware waits, without timeout, for the
 *      cancel pin to go low; at most CANCEL_POLLS_MAX waits are explored.
 *      After the bad-magic latch 3 idle quanta are explored.
 *  E5  At most REQS_MAX requests are started; pushes never block.
 */
#ifndef BIO_H
#define BIO_H
#include <stdint.h>
#include "aegis_regs.h"

#ifndef REQS_MAX
#define REQS_MAX 2
#endif
#define CANCEL_POLLS_MAX 2

uint32_t nondet_u32(void);

#ifdef CHAN_SPI
#define WATCH ((1u << AEGIS_PIN_SPI_SCK) | (1u << AEGIS_PIN_SPI_MOSI) | (1u << AEGIS_PIN_SPI_CS))
#define CANCEL_PIN (1u << AEGIS_PIN_SPI_CANCEL)
#define MY_OP AEGIS_OP_SPI_XFER
#define MY_PROTO AEGIS_PROTO_SPI
#define MY_EP_XFER AEGIS_ENDPOINT_SPI
#define REQ_BANK 1
#define RES_BANK 3
#else
#define WATCH (1u << AEGIS_PIN_UART_TX)
#define CANCEL_PIN (1u << AEGIS_PIN_UART_CANCEL)
#define MY_OP AEGIS_OP_UART_XFER
#define MY_PROTO AEGIS_PROTO_UART
#define MY_EP_XFER AEGIS_ENDPOINT
#define REQ_BANK 0
#define RES_BANK 2
#endif

/* ---- monitor state ---- */
static uint32_t g_mask, g_pins, g_t;
static uint32_t m_phase;      /* 0 header, 1 payload, 2 result words, 3 latched */
static uint32_t m_hidx, m_hdr[3];
static uint32_t m_exp, m_npay, m_len, m_txn, m_xfer;
static uint32_t m_pay_left, m_res_left, m_reqs, m_started, m_cancel_polls;
static uint32_t m_latched_quanta, m_done_after_latch;

/* expected status, written from the spec's check order */
static uint32_t spec_status(uint32_t w0, uint32_t w1, uint32_t w2) {
    uint32_t magic = w0 >> 24, op = (w0 >> 20) & 15u, proto = (w0 >> 16) & 15u;
    uint32_t ep = (w0 >> 12) & 15u, len = w1 & 0xFFFFu;
    if (magic != AEGIS_MAGIC) return AEGIS_ST_ERR_BAD_MAGIC;
    if (op != MY_OP && op != AEGIS_OP_PING) return AEGIS_ST_ERR_BAD_OPCODE;
    if (op == MY_OP && proto != MY_PROTO) return AEGIS_ST_ERR_BAD_PROTOCOL;
    if (op == MY_OP && ep != MY_EP_XFER) return AEGIS_ST_ERR_BAD_ENDPOINT;
    if (op == AEGIS_OP_PING && ep != AEGIS_ENDPOINT) return AEGIS_ST_ERR_BAD_ENDPOINT;
    if (op == MY_OP && (len == 0u || len > AEGIS_MAX_LEN)) return AEGIS_ST_ERR_BAD_LENGTH;
    if (op == AEGIS_OP_PING && len != 0u) return AEGIS_ST_ERR_BAD_LENGTH;
    if (w2 > AEGIS_MAX_TIMEOUT_QUANTA) return AEGIS_ST_ERR_BAD_TIMEOUT;
    return AEGIS_ST_OK;
}
/* payload words that belong to a rejected or accepted request */
static uint32_t spec_npay(uint32_t w0, uint32_t w1) {
    uint32_t op = (w0 >> 20) & 15u, len = w1 & 0xFFFFu;
    if ((w0 >> 24) != AEGIS_MAGIC) return 0;
    if (op != AEGIS_OP_UART_XFER && op != AEGIS_OP_SPI_XFER) return 0;
    if (len == 0u || len > AEGIS_MAX_LEN) return 0;
    return (len + 3u) / 4u;
}

static uint32_t m_req_pop(void) {
    __CPROVER_assert(m_phase != 3, "P2 no request word consumed after bad-magic latch");
    __CPROVER_assert(m_phase != 2, "P3 no request word consumed while a result is owed");
    uint32_t w = nondet_u32();
    if (m_phase == 0) {
        if (m_hidx == 0) { __CPROVER_assume(m_reqs < REQS_MAX); m_reqs++; m_started = 1; }
        m_hdr[m_hidx++] = w;
        if (m_hidx == 3) {
            m_hidx = 0;
            m_exp = spec_status(m_hdr[0], m_hdr[1], m_hdr[2]);
            m_npay = spec_npay(m_hdr[0], m_hdr[1]);
            m_len = m_hdr[1] & 0xFFFFu; m_txn = m_hdr[1] >> 16;
            m_xfer = (m_exp == AEGIS_ST_OK) && (((m_hdr[0] >> 20) & 15u) == MY_OP);
            m_pay_left = (m_exp == AEGIS_ST_ERR_BAD_MAGIC) ? 0 : m_npay;
            m_res_left = m_xfer ? m_npay + 1 : 1;
            m_cancel_polls = 0;
            m_phase = m_pay_left ? 1 : 2;
        }
    } else { /* payload */
        if (--m_pay_left == 0) m_phase = 2;
    }
    return w;
}
static void m_res_push(uint32_t v) {
    __CPROVER_assert(m_phase != 3, "P2 no result word after bad-magic latch");
    __CPROVER_assert(m_phase == 2, "P4 result only after the whole request was consumed");
    if (--m_res_left == 0) {
        uint32_t st = (v >> 8) & 0xFFu, done = v & 0xFFu;
        __CPROVER_assert((v >> 16) == m_txn, "P5 result carries the request's transaction id");
        if (m_exp != AEGIS_ST_OK)
            __CPROVER_assert(st == m_exp && done == 0, "P5 rejected request reports the spec status, 0 bytes");
        else if (!m_xfer)
            __CPROVER_assert(st == AEGIS_ST_OK && done == 0, "P5 ping reports OK");
        else {
            __CPROVER_assert(st == AEGIS_ST_OK || st == AEGIS_ST_ERR_CANCELLED ||
                             st == AEGIS_ST_ERR_RX_TIMEOUT || st == AEGIS_ST_ERR_FRAMING,
                             "P5 accepted transfer ends with a transfer status");
            __CPROVER_assert(done <= m_len, "P5 bytes_done <= len");
            if (st == AEGIS_ST_OK) __CPROVER_assert(done == m_len, "P5 OK means all bytes done");
        }
        m_phase = (m_exp == AEGIS_ST_ERR_BAD_MAGIC) ? 3 : 0;
    }
}
static void m_pins(uint32_t newv) {
    if (m_started && ((newv ^ g_pins) & WATCH))
        __CPROVER_assert(m_xfer && m_phase == 2,
                         "P1 bus pins move only inside an accepted transfer");
    g_pins = newv;
}

static inline uint32_t pop_fifo0(void) { __CPROVER_assert(REQ_BANK == 0, "bank"); return m_req_pop(); }
static inline uint32_t pop_fifo1(void) { __CPROVER_assert(REQ_BANK == 1, "bank"); return m_req_pop(); }
static inline uint32_t pop_fifo2(void) { __CPROVER_assert(0, "bank"); return 0; }
static inline uint32_t pop_fifo3(void) { __CPROVER_assert(0, "bank"); return 0; }
static inline void push_fifo0(uint32_t v) { __CPROVER_assert(0, "bank"); }
static inline void push_fifo1(uint32_t v) { __CPROVER_assert(0, "bank"); }
static inline void push_fifo2(uint32_t v) { __CPROVER_assert(RES_BANK == 2, "bank"); m_res_push(v); }
static inline void push_fifo3(uint32_t v) { __CPROVER_assert(RES_BANK == 3, "bank"); m_res_push(v); }

static inline void set_gpio_mask(uint32_t mask) { g_mask = mask; }
static inline void set_gpio_pins(uint32_t val) { m_pins(g_pins | (val & g_mask)); }
static inline void clear_gpio_pins_n(uint32_t val_n) { m_pins(g_pins & (val_n | ~g_mask)); }
static inline void set_output_pins(uint32_t val) { (void)val; }
static inline void set_input_pins(uint32_t val) { (void)val; }
static inline uint32_t read_gpio_pins(void) {
    uint32_t in = nondet_u32();
    return in;
}
static inline void wait_quantum(void) {
    if (m_phase == 3) { __CPROVER_assume(m_latched_quanta < 3); m_latched_quanta++; }
    else { __CPROVER_assume(m_cancel_polls < CANCEL_POLLS_MAX); m_cancel_polls++; }
}
static inline uint32_t aclk_counter(void) {
    uint32_t d = nondet_u32();
#ifdef TIME_WRAP30
    /* P5.12: arbitrary start value, same step as TIME_IDEAL, so the wrap
     * can fall anywhere and no single wait spans 2^29 counts. */
    static uint32_t g_t_init;
    if (!g_t_init) { g_t = nondet_u32(); g_t_init = 1; }
    __CPROVER_assume(d >= (1u << 21) && d <= (1u << 22));
    g_t += d;
    return g_t & 0x3FFFFFFFu;
#else
    __CPROVER_assume(d >= (1u << 21) && d <= (1u << 22));
    g_t += d;
    return g_t;
#endif
}
#endif
