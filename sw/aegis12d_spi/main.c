#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define SCK_MASK  (1u << AEGIS_PIN_SPI_SCK)
#define MOSI_MASK (1u << AEGIS_PIN_SPI_MOSI)
#define MISO_MASK (1u << AEGIS_PIN_SPI_MISO)
#define CS_MASK   (1u << AEGIS_PIN_SPI_CS)
#define RDY_MASK  (1u << AEGIS_PIN_SPI_READY)
#define DON_MASK  (1u << AEGIS_PIN_SPI_DONE)
#define CANCEL_MASK (1u << AEGIS_PIN_SPI_CANCEL)
#define OUT_MASK  (SCK_MASK | MOSI_MASK | CS_MASK | RDY_MASK | DON_MASK)

static inline uint32_t now(void) { return aclk_counter(); }

/* aclk_counter() is 30 bits wide. Compare modulo 2^30: bit 29 of the
 * difference is the sign. Valid for waits shorter than 2^29 counts. */
static inline uint32_t before(uint32_t deadline) {
    return (now() - deadline) & 0x20000000u;
}

static inline void wait_until(uint32_t deadline) {
    while (before(deadline)) { }
}

static inline void pin_high(uint32_t mask) {
    set_gpio_mask(mask);
    set_gpio_pins(mask);
}

static inline void pin_low(uint32_t mask) {
    set_gpio_mask(mask);
    clear_gpio_pins_n(0);
}

static inline uint32_t cancel_pending(void) {
    return (read_gpio_pins() & CANCEL_MASK) != 0;
}

static uint32_t payload_words(uint32_t w0, uint32_t w1) {
    uint32_t op = (w0 >> 20) & 0xFu;
    uint32_t len = w1 & 0xFFFFu;
    if ((w0 >> 24) != AEGIS_MAGIC) return 0;
    if ((op != AEGIS_OP_UART_XFER && op != AEGIS_OP_SPI_XFER) ||
        len == 0 || len > AEGIS_MAX_LEN) return 0;
    return (len + 3u) >> 2;
}

static void discard_payload(uint32_t count) {
    while (count--) (void)pop_fifo1();
}

static uint32_t spi_bit(uint32_t mosi_bit) {
    uint32_t t = now();
    if (mosi_bit) pin_high(MOSI_MASK);
    else pin_low(MOSI_MASK);
    wait_until(t + AEGIS_SPI_HALF_PERIOD_FCLK);
    pin_high(SCK_MASK);
    wait_until(t + AEGIS_SPI_HALF_PERIOD_FCLK + AEGIS_SPI_SAMPLE_OFFSET_FCLK);
    uint32_t miso = (read_gpio_pins() & MISO_MASK) ? 1u : 0u;
    wait_until(t + AEGIS_SPI_CLOCKS_PER_BIT_FCLK);
    pin_low(SCK_MASK);
    return miso;
}

static uint8_t spi_byte(uint8_t tx_byte) {
    uint8_t rx_byte = 0;
    for (int bit = 7; bit >= 0; bit--) {
        uint32_t mosi = (tx_byte >> bit) & 1u;
        uint32_t miso = spi_bit(mosi);
        rx_byte |= (uint8_t)(miso << bit);
    }
    return rx_byte;
}

void main(void) {
    set_gpio_mask(OUT_MASK);
    set_output_pins(OUT_MASK);
    set_gpio_mask(MISO_MASK);
    set_input_pins(MISO_MASK);
    set_gpio_mask(CANCEL_MASK);
    set_input_pins(CANCEL_MASK);
    pin_low(SCK_MASK);
    pin_high(CS_MASK);
    pin_low(MOSI_MASK);
    pin_low(RDY_MASK);
    pin_low(DON_MASK);

    for (;;) {
        uint32_t w0 = pop_fifo1();
        pin_low(DON_MASK);
        uint32_t w1 = pop_fifo1();
        uint32_t w2 = pop_fifo1();
        uint32_t txn_id = w1 >> 16;
        uint32_t len = w1 & 0xFFFFu;
        uint32_t timeout = w2;
        uint32_t op = (w0 >> 20) & 0xFu;
        uint32_t proto = (w0 >> 16) & 0xFu;
        uint32_t ep = (w0 >> 12) & 0xFu;
        uint32_t npay = payload_words(w0, w1);
        uint32_t status = AEGIS_ST_OK;
        uint32_t bytes_done = 0;
        uint32_t tx_words[AEGIS_PAYLOAD_WORDS_MAX] = {0};
        uint32_t rx_words[AEGIS_PAYLOAD_WORDS_MAX] = {0};

        if ((w0 >> 24) != AEGIS_MAGIC) status = AEGIS_ST_ERR_BAD_MAGIC;
        else if (op != AEGIS_OP_SPI_XFER && op != AEGIS_OP_PING)
            status = AEGIS_ST_ERR_BAD_OPCODE;
        else if (op == AEGIS_OP_SPI_XFER && proto != AEGIS_PROTO_SPI)
            status = AEGIS_ST_ERR_BAD_PROTOCOL;
        else if (op == AEGIS_OP_SPI_XFER && ep != AEGIS_ENDPOINT_SPI)
            status = AEGIS_ST_ERR_BAD_ENDPOINT;
        else if (op == AEGIS_OP_PING && ep != AEGIS_ENDPOINT)
            status = AEGIS_ST_ERR_BAD_ENDPOINT;
        else if (op == AEGIS_OP_SPI_XFER &&
                 (len == 0u || len > AEGIS_MAX_LEN))
            status = AEGIS_ST_ERR_BAD_LENGTH;
        else if (op == AEGIS_OP_PING && len != 0u)
            status = AEGIS_ST_ERR_BAD_LENGTH;
        else if (timeout > AEGIS_MAX_TIMEOUT_QUANTA)
            status = AEGIS_ST_ERR_BAD_TIMEOUT;

        if (status == AEGIS_ST_ERR_BAD_MAGIC) {
            /* Untrusted header: no request boundary exists. Report once and
               stop reading the request bank until the host restarts this core. */
            push_fifo3((txn_id << 16) | (status << 8));
            pin_high(DON_MASK);
            for (;;) wait_quantum();
        }
        if (status != AEGIS_ST_OK) {
            discard_payload(npay);
            push_fifo3((txn_id << 16) | (status << 8));
            pin_high(DON_MASK);
            continue;
        }
        if (op == AEGIS_OP_PING) {
            push_fifo3((txn_id << 16) | (AEGIS_ST_OK << 8));
            pin_high(DON_MASK);
            continue;
        }

        for (uint32_t i = 0; i < npay; i++) tx_words[i] = pop_fifo1();
        while (cancel_pending()) wait_quantum();
        pin_high(RDY_MASK);
        pin_low(CS_MASK);
        for (uint32_t i = 0; i < len; i++) {
            if (cancel_pending()) {
                status = AEGIS_ST_ERR_CANCELLED;
                break;
            }
            uint8_t tx_byte = (uint8_t)((tx_words[i >> 2] >> (8u * (i & 3u))) & 0xFFu);
            uint8_t rx_byte = spi_byte(tx_byte);
            rx_words[i >> 2] |= (uint32_t)rx_byte << (8u * (i & 3u));
            bytes_done++;
            if (cancel_pending()) {
                status = AEGIS_ST_ERR_CANCELLED;
                break;
            }
        }
        pin_high(CS_MASK);
        pin_low(SCK_MASK);
        pin_low(MOSI_MASK);
        pin_low(RDY_MASK);

        for (uint32_t i = 0; i < npay; i++) push_fifo3(rx_words[i]);
        push_fifo3((txn_id << 16) | (status << 8) | (bytes_done & 0xFFu));
        pin_high(DON_MASK);
    }
}
