#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define TX_MASK  (1u << AEGIS_PIN_UART_TX)
#define RX_MASK  (1u << AEGIS_PIN_UART_RX)
#define RDY_MASK (1u << AEGIS_PIN_UART_READY)
#define DON_MASK (1u << AEGIS_PIN_UART_DONE)
#define PLAIN_PAYLOAD_WORDS (AEGIS_PAYLOAD_WORDS_MAX + 1u)

static inline uint32_t now(void) { return aclk_counter(); }

static inline void wait_until(uint32_t deadline) {
    while ((int32_t)(now() - deadline) < 0) { }
}

static inline void pin_high(uint32_t mask) {
    set_gpio_mask(mask);
    set_gpio_pins(mask);
}

static inline void pin_low(uint32_t mask) {
    set_gpio_mask(mask);
    clear_gpio_pins_n(0);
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

static uint8_t uart_rx_byte(void) {
    while (read_gpio_pins() & RX_MASK) { }
    uint32_t base = now() - AEGIS_RX_LAG_EST;
    wait_until(base + AEGIS_BIT_FCLK / 2u);
    uint32_t acc = 0;
    for (uint32_t bit = 0; bit < 8; bit++) {
        wait_until(base + AEGIS_BIT_FCLK + AEGIS_BIT_FCLK / 2u +
                   bit * AEGIS_BIT_FCLK);
        if (read_gpio_pins() & RX_MASK) acc |= 1u << bit;
    }
    wait_until(base + 9u * AEGIS_BIT_FCLK + AEGIS_BIT_FCLK / 2u);
    return (uint8_t)acc;
}

void main(void) {
    set_gpio_mask(TX_MASK | RDY_MASK | DON_MASK);
    set_output_pins(TX_MASK | RDY_MASK | DON_MASK);
    set_gpio_mask(RX_MASK);
    set_input_pins(RX_MASK);
    pin_high(TX_MASK);
    pin_low(RDY_MASK);
    pin_low(DON_MASK);

    for (;;) {
        (void)pop_fifo0();
        pin_low(DON_MASK);
        uint32_t w1 = pop_fifo0();
        (void)pop_fifo0();
        uint32_t txn_id = w1 >> 16;
        uint32_t len = w1 & 0xFFFFu;
        uint32_t npay = (len + 3u) >> 2;
        uint32_t tx_words[PLAIN_PAYLOAD_WORDS];
        uint32_t rx_words[PLAIN_PAYLOAD_WORDS];
        volatile uint32_t *rx_zero = rx_words;
        uint32_t zero_words = npay > AEGIS_PAYLOAD_WORDS_MAX
            ? npay : AEGIS_PAYLOAD_WORDS_MAX;
        for (uint32_t i = 0; i < zero_words; i++) rx_zero[i] = 0;

        for (uint32_t i = 0; i < npay; i++) tx_words[i] = pop_fifo0();
        for (uint32_t i = 0; i < len; i++) {
            uart_tx_byte((uint8_t)(tx_words[i >> 2] >> (8u * (i & 3u))));
        }
        if (len) {
            pin_high(RDY_MASK);
            for (uint32_t i = 0; i < len; i++) {
                uint8_t byte = uart_rx_byte();
                rx_words[i >> 2] |= (uint32_t)byte << (8u * (i & 3u));
            }
            pin_low(RDY_MASK);
        }
        pin_high(TX_MASK);

        for (uint32_t i = 0; i < npay; i++) push_fifo2(rx_words[i]);
        push_fifo2((txn_id << 16) | (AEGIS_ST_OK << 8) | (len & 0xFFu));
        pin_high(DON_MASK);
    }
}
