// AEGIS-BIO v1 firmware — policy-bearing verified UART I/O engine (core 0).
// Transaction protocol: spec/transaction_spec.json (3-word header + payload,
// FIFO bank 0, READY/DONE handshake pins). Policy is compile-time (this binary).
// Streaming design: no global buffers (avoids %lo relocation addi -> BUG2 erratum).
#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define TX_MASK  (1u << AEGIS_PIN_UART_TX)
#define RX_MASK  (1u << AEGIS_PIN_UART_RX)
#define RDY_MASK (1u << AEGIS_PIN_READY)
#define DON_MASK (1u << AEGIS_PIN_DONE)

// aclk_counter() counts ACLK (fclk) cycles — verified in bio_bdma.sv
// (core_clk_count increments on posedge aclk), NOT divided core clocks.
// All timing below is in fclk ticks; 125000 baud = 8us = 560 fclk cycles @70MHz.
static inline uint32_t now(void) { return aclk_counter(); }

// Wait until fclk counter reaches deadline (wrap-safe, intervals < 2^31).
static inline void wait_until(uint32_t deadline) {
    while ((int32_t)(now() - deadline) < 0) { }
}

static inline void pin_high(uint32_t mask) { set_gpio_mask(mask); set_gpio_pins(mask); }
static inline void pin_low(uint32_t mask)  { set_gpio_mask(mask); clear_gpio_pins_n(0); }

// UART 8N1 bit-bang, LSB first. Bit boundaries locked to fclk counter schedule.
static void uart_tx_byte(uint8_t b) {
    uint32_t t = now();
    pin_low(TX_MASK);
    wait_until(t + AEGIS_BIT_FCLK);                   // start bit
    for (int i = 0; i < 8; i++) {
        if (b & (1u << i)) pin_high(TX_MASK); else pin_low(TX_MASK);
        wait_until(t + (uint32_t)(i + 2) * AEGIS_BIT_FCLK);
    }
    pin_high(TX_MASK);                                // stop bit
    wait_until(t + 10u * AEGIS_BIT_FCLK);
}

// timeout is in fclk ticks (aclk_counter domain). Returns 0 on OK, else AEGIS_ST_ERR_*.
static uint32_t uart_rx_byte(uint32_t timeout, uint8_t *out) {
    uint32_t deadline = now() + timeout;
    while (read_gpio_pins() & RX_MASK) {               // idle high; wait start edge
        if ((int32_t)(now() - deadline) >= 0) return AEGIS_ST_ERR_RX_TIMEOUT;
    }
    uint32_t base = now() - AEGIS_RX_LAG_EST;          // estimated edge time (fclk ticks)
    wait_until(base + AEGIS_BIT_FCLK / 2);             // start-bit center
    uint32_t acc = 0;
    for (int i = 0; i < 8; i++) {
        wait_until(base + AEGIS_BIT_FCLK + AEGIS_BIT_FCLK / 2 + (uint32_t)i * AEGIS_BIT_FCLK);
        if (read_gpio_pins() & RX_MASK) acc |= (1u << i);
    }
    wait_until(base + 9u * AEGIS_BIT_FCLK + AEGIS_BIT_FCLK / 2);  // stop-bit center
    *out = (uint8_t)acc;
    return (read_gpio_pins() & RX_MASK) ? 0u : AEGIS_ST_ERR_FRAMING;
}

void main(void) {
    set_gpio_mask(TX_MASK | RDY_MASK | DON_MASK);
    set_output_pins(TX_MASK | RDY_MASK | DON_MASK);
    set_gpio_mask(RX_MASK);
    set_input_pins(RX_MASK);
    pin_high(TX_MASK);        // UART idle
    pin_low(RDY_MASK);
    pin_low(DON_MASK);

    // P1: exactly one transaction per boot. FIFO bank 0 is a shared queue: after we
    // push results, looping back to pop_fifo0() would read our own words (loopback).
    // The host sends one header(+payload) batch per sim run, so we process once
    // and then idle on quantum boundaries with DONE held high.
    pin_low(DON_MASK);
    uint32_t w0 = pop_fifo0();
    uint32_t w1 = pop_fifo0();
    uint32_t w2 = pop_fifo0();
        uint32_t txn_id  = w1 >> 16;
        uint32_t len     = w1 & 0xFFFFu;
        uint32_t timeout = w2;
        uint32_t op    = (w0 >> 20) & 0xFu;
        uint32_t proto = (w0 >> 16) & 0xFu;
        uint32_t ep    = (w0 >> 12) & 0xFu;

        uint32_t status = AEGIS_ST_OK;
        uint32_t bytes_done = 0;

        if ((w0 >> 24) != AEGIS_MAGIC) status = AEGIS_ST_ERR_BAD_MAGIC;
        else if (op != AEGIS_OP_UART_XFER && op != AEGIS_OP_PING) status = AEGIS_ST_ERR_BAD_OPCODE;
        else if (op == AEGIS_OP_UART_XFER && proto != AEGIS_PROTO_UART) status = AEGIS_ST_ERR_BAD_PROTOCOL;
        else if (ep != AEGIS_ENDPOINT) status = AEGIS_ST_ERR_BAD_ENDPOINT;
        else if (op == AEGIS_OP_UART_XFER && (len == 0u || len > AEGIS_MAX_LEN)) status = AEGIS_ST_ERR_BAD_LENGTH;
        else if (op == AEGIS_OP_PING && len != 0u) status = AEGIS_ST_ERR_BAD_LENGTH;
        else if (timeout > AEGIS_MAX_TIMEOUT_QUANTA) status = AEGIS_ST_ERR_BAD_TIMEOUT;

        if (status != AEGIS_ST_OK) {
            // rejected: no pin activity, no payload popped (host sends header only)
            push_fifo0((txn_id << 16) | (status << 8) | 0u);
        } else if (op == AEGIS_OP_PING) {
            push_fifo0((txn_id << 16) | (AEGIS_ST_OK << 8) | 0u);
        } else {
        uint32_t npay = (len + 3u) >> 2;

        // TX phase: stream payload word by word, LSB-first bytes.
        for (uint32_t i = 0; i < npay; i++) {
            uint32_t w = pop_fifo0();
            uint32_t n = len - i * 4u;
            if (n > 4u) n = 4u;
            for (uint32_t j = 0; j < n; j++)
                uart_tx_byte((uint8_t)(w >> (8u * j)));
        }

        // RX phase: accumulate bytes in a register, push every 4 (zero-padded).
        pin_high(RDY_MASK);
        uint32_t rx_err = 0;
        uint32_t rx_word = 0;
        uint32_t pushed = 0;
        for (uint32_t i = 0; i < len; i++) {
            uint8_t b = 0;
            uint32_t e = uart_rx_byte(timeout, &b);
            if (e) { rx_err = e; break; }
            bytes_done++;
            rx_word |= (uint32_t)b << (8u * (i & 3u));
            if ((i & 3u) == 3u || i == len - 1u) {
                push_fifo0(rx_word);
                pushed++;
                rx_word = 0;
            }
        }
        pin_low(RDY_MASK);
        if (rx_err) status = rx_err;
        // Spec: result_data always has ceil(len/4) words; unreceived bytes = 0x00.
        while (pushed < npay) {
            push_fifo0(rx_word);
            rx_word = 0;
            pushed++;
        }
        push_fifo0((txn_id << 16) | (status << 8) | (bytes_done & 0xFFu));
        }
    pin_high(DON_MASK);
    for (;;) wait_quantum();      // idle: DONE stays high, no further FIFO traffic
}
