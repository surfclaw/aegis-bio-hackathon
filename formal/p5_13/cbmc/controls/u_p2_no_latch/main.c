#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define TX_MASK  (1u << AEGIS_PIN_UART_TX)
#define RX_MASK  (1u << AEGIS_PIN_UART_RX)
#define RDY_MASK (1u << AEGIS_PIN_UART_READY)
#define DON_MASK (1u << AEGIS_PIN_UART_DONE)
#define CANCEL_MASK (1u << AEGIS_PIN_UART_CANCEL)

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
    while (count--) (void)pop_fifo0();
}

static void uart_tx_byte(uint8_t byte) {
    uint32_t t = now();
    pin_low(TX_MASK);
    wait_until(t + AEGIS_BIT_FCLK);
    for (uint32_t bit = 0; bit < 8; bit++) {
        if (byte & (1u << bit)) pin_high(TX_MASK);
        else pin_low(TX_MASK);
        wait_until(t + (bit + 2u) * AEGIS_BIT_FCLK);
    }
    pin_high(TX_MASK);
    wait_until(t + 10u * AEGIS_BIT_FCLK);
}

static uint32_t uart_rx_byte(uint32_t timeout, uint8_t *out) {
    uint32_t deadline = now() + timeout;
    while (read_gpio_pins() & RX_MASK) {
        if (cancel_pending()) return AEGIS_ST_ERR_CANCELLED;
        if (!before(deadline)) return AEGIS_ST_ERR_RX_TIMEOUT;
    }
    uint32_t base = now() - AEGIS_RX_LAG_EST;
    wait_until(base + AEGIS_BIT_FCLK / 2u);
    uint32_t acc = 0;
    for (uint32_t bit = 0; bit < 8; bit++) {
        wait_until(base + AEGIS_BIT_FCLK + AEGIS_BIT_FCLK / 2u +
                   bit * AEGIS_BIT_FCLK);
        if (read_gpio_pins() & RX_MASK) acc |= 1u << bit;
    }
    wait_until(base + 9u * AEGIS_BIT_FCLK + AEGIS_BIT_FCLK / 2u);
    *out = (uint8_t)acc;
    return (read_gpio_pins() & RX_MASK) ? AEGIS_ST_OK : AEGIS_ST_ERR_FRAMING;
}

void main(void) {
    set_gpio_mask(TX_MASK | RDY_MASK | DON_MASK);
    set_output_pins(TX_MASK | RDY_MASK | DON_MASK);
    set_gpio_mask(RX_MASK);
    set_input_pins(RX_MASK);
    set_gpio_mask(CANCEL_MASK);
    set_input_pins(CANCEL_MASK);
    pin_high(TX_MASK);
    pin_low(RDY_MASK);
    pin_low(DON_MASK);

    for (;;) {
        uint32_t w0 = pop_fifo0();
        pin_low(DON_MASK);
        uint32_t w1 = pop_fifo0();
        uint32_t w2 = pop_fifo0();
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
        else if (op != AEGIS_OP_UART_XFER && op != AEGIS_OP_PING)
            status = AEGIS_ST_ERR_BAD_OPCODE;
        else if (op == AEGIS_OP_UART_XFER && proto != AEGIS_PROTO_UART)
            status = AEGIS_ST_ERR_BAD_PROTOCOL;
        else if (ep != AEGIS_ENDPOINT)
            status = AEGIS_ST_ERR_BAD_ENDPOINT;
        else if (op == AEGIS_OP_UART_XFER &&
                 (len == 0u || len > AEGIS_MAX_LEN))
            status = AEGIS_ST_ERR_BAD_LENGTH;
        else if (op == AEGIS_OP_PING && len != 0u)
            status = AEGIS_ST_ERR_BAD_LENGTH;
        else if (timeout > AEGIS_MAX_TIMEOUT_QUANTA)
            status = AEGIS_ST_ERR_BAD_TIMEOUT;

        if (status == AEGIS_ST_ERR_BAD_MAGIC) {
            /* Untrusted header: no request boundary exists. Report once and
               stop reading the request bank until the host restarts this core. */
            push_fifo2((txn_id << 16) | (status << 8));
            pin_high(DON_MASK);
            for (int k = 0; k < 2; k++) wait_quantum(); continue;
        }
        if (status != AEGIS_ST_OK) {
            discard_payload(npay);
            push_fifo2((txn_id << 16) | (status << 8));
            pin_high(DON_MASK);
            continue;
        }
        if (op == AEGIS_OP_PING) {
            push_fifo2((txn_id << 16) | (AEGIS_ST_OK << 8));
            pin_high(DON_MASK);
            continue;
        }

        for (uint32_t i = 0; i < npay; i++) tx_words[i] = pop_fifo0();
        while (cancel_pending()) wait_quantum();
        for (uint32_t i = 0; i < len; i++) {
            if (cancel_pending()) {
                status = AEGIS_ST_ERR_CANCELLED;
                break;
            }
            uart_tx_byte((uint8_t)((tx_words[i >> 2] >> (8u * (i & 3u))) & 0xFFu));
            if (cancel_pending()) {
                status = AEGIS_ST_ERR_CANCELLED;
                break;
            }
        }

        if (status == AEGIS_ST_OK) {
            pin_high(RDY_MASK);
            for (uint32_t i = 0; i < len; i++) {
                if (cancel_pending()) {
                    status = AEGIS_ST_ERR_CANCELLED;
                    break;
                }
                uint8_t byte = 0;
                uint32_t rx_status = uart_rx_byte(timeout, &byte);
                if (rx_status != AEGIS_ST_OK) {
                    status = rx_status;
                    break;
                }
                rx_words[i >> 2] |= (uint32_t)byte << (8u * (i & 3u));
                bytes_done++;
                if (cancel_pending()) {
                    status = AEGIS_ST_ERR_CANCELLED;
                    break;
                }
            }
            pin_low(RDY_MASK);
        }
        pin_high(TX_MASK);

        for (uint32_t i = 0; i < npay; i++) push_fifo2(rx_words[i]);
        push_fifo2((txn_id << 16) | (status << 8) | (bytes_done & 0xFFu));
        pin_high(DON_MASK);
    }
}
