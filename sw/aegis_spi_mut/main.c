// AEGIS-BIO v1.1 firmware — policy-bearing verified SPI I/O engine (core 0).
// Transaction protocol: spec/transaction_spec.json v1.1 (3-word header + payload,
// FIFO bank 0, READY/DONE handshake pins). Policy is compile-time (this binary).
// SPI0 master: mode 0 (CPOL=0/CPHA=0), MSB-first, CS active-low, full-duplex.
// Streaming design: no global buffers (avoids %lo relocation addi -> BUG2 erratum).
#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define SCK_MASK  (1u << AEGIS_PIN_SPI_SCK)
#define MOSI_MASK (1u << AEGIS_PIN_SPI_MOSI)
#define MISO_MASK (1u << AEGIS_PIN_SPI_MISO)
#define CS_MASK   (1u << AEGIS_PIN_SPI_CS)
#define RDY_MASK  (1u << AEGIS_PIN_READY)
#define DON_MASK  (1u << AEGIS_PIN_DONE)
#define OUT_MASK  (SCK_MASK | MOSI_MASK | CS_MASK | RDY_MASK | DON_MASK)

// aclk_counter() counts ACLK (fclk) cycles (verified in bio_bdma.sv) = fclk ticks.
static inline uint32_t now(void) { return aclk_counter(); }

// Wait until fclk counter reaches deadline (wrap-safe, intervals < 2^31).
static inline void wait_until(uint32_t deadline) {
    while ((int32_t)(now() - deadline) < 0) { }
}

static inline void pin_high(uint32_t mask) { set_gpio_mask(mask); set_gpio_pins(mask); }
static inline void pin_low(uint32_t mask)  { set_gpio_mask(mask); clear_gpio_pins_n(0); }

// One SPI bit cell, MSB-first, mode 0. Bit period = AEGIS_SPI_CLOCKS_PER_BIT_FCLK.
// SCK rises at +half, MISO sampled at +half+sample_offset (mid high phase),
// SCK falls at +period. MOSI must be set before calling (held through high phase).
// Returns sampled MISO bit (0/1).
static uint32_t spi_bit(uint32_t mosi_bit) {
    uint32_t t = now();
    if (mosi_bit) pin_high(MOSI_MASK); else pin_low(MOSI_MASK);
    wait_until(t + AEGIS_SPI_HALF_PERIOD_FCLK);          // SCK rise
    pin_high(SCK_MASK);
    wait_until(t + AEGIS_SPI_HALF_PERIOD_FCLK + AEGIS_SPI_SAMPLE_OFFSET_FCLK);
    uint32_t miso = (read_gpio_pins() & MISO_MASK) ? 1u : 0u;
    wait_until(t + AEGIS_SPI_CLOCKS_PER_BIT_FCLK);       // SCK fall
    pin_low(SCK_MASK);
    return miso;
}

void main(void) {
    set_gpio_mask(OUT_MASK);
    set_output_pins(OUT_MASK);
    set_gpio_mask(MISO_MASK);
    set_input_pins(MISO_MASK);
    pin_low(SCK_MASK);
    pin_high(CS_MASK);     // CS idle high (active-low)
    pin_low(MOSI_MASK);
    pin_low(RDY_MASK);
    pin_low(DON_MASK);

    // P1/P2: exactly one transaction per boot (shared FIFO queue loopback hazard).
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

    if (0) status = AEGIS_ST_ERR_BAD_MAGIC;  /* MUTATION: magic check removed */
    else if (op != AEGIS_OP_SPI_XFER && op != AEGIS_OP_PING) status = AEGIS_ST_ERR_BAD_OPCODE;
    else if (op == AEGIS_OP_SPI_XFER && proto != AEGIS_PROTO_SPI) status = AEGIS_ST_ERR_BAD_PROTOCOL;
    else if (op == AEGIS_OP_SPI_XFER && ep != AEGIS_ENDPOINT_SPI) status = AEGIS_ST_ERR_BAD_ENDPOINT;
    else if (op == AEGIS_OP_PING && ep != AEGIS_ENDPOINT) status = AEGIS_ST_ERR_BAD_ENDPOINT;
    else if (op == AEGIS_OP_SPI_XFER && (len == 0u || len > AEGIS_MAX_LEN)) status = AEGIS_ST_ERR_BAD_LENGTH;
    else if (op == AEGIS_OP_PING && len != 0u) status = AEGIS_ST_ERR_BAD_LENGTH;
    else if (timeout > AEGIS_MAX_TIMEOUT_QUANTA) status = AEGIS_ST_ERR_BAD_TIMEOUT;

    if (status != AEGIS_ST_OK) {
        // rejected: no pin activity, no payload popped (host sends header only)
        push_fifo0((txn_id << 16) | (status << 8) | 0u);
    } else if (op == AEGIS_OP_PING) {
        push_fifo0((txn_id << 16) | (AEGIS_ST_OK << 8) | 0u);
    } else {
    uint32_t npay = (len + 3u) >> 2;
    uint32_t cur_word = 0;
    uint32_t have_word = 0;

    pin_high(RDY_MASK);          // handshake: host may start watching CS/SCK
    pin_low(CS_MASK);            // CS assert (active-low)
    uint32_t rx_word = 0;
    uint32_t pushed = 0;
    for (uint32_t i = 0; i < len; i++) {
        if (!have_word) {
            cur_word = pop_fifo0();
            have_word = 1;
        }
        uint32_t tx_byte = (cur_word >> (8u * (i & 3u))) & 0xFFu;
        uint32_t rx_byte = 0;
        for (int b = 7; b >= 0; b--) {           // MSB first
            uint32_t mbit = (tx_byte >> b) & 1u;
            uint32_t rbit = spi_bit(mbit);
            rx_byte |= rbit << b;
        }
        bytes_done++;
        rx_word |= rx_byte << (8u * (i & 3u));
        if ((i & 3u) == 3u || i == len - 1u) {
            push_fifo0(rx_word);
            pushed++;
            rx_word = 0;
        }
        if ((i & 3u) == 3u) have_word = 0;        // consumed all 4 bytes of word
    }
    pin_high(CS_MASK);           // CS deassert
    pin_low(RDY_MASK);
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
