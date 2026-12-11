#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define SCK_MASK  (1u << AEGIS_PIN_SPI_SCK)
#define MOSI_MASK (1u << AEGIS_PIN_SPI_MOSI)
#define MISO_MASK (1u << AEGIS_PIN_SPI_MISO)
#define CS_MASK   (1u << AEGIS_PIN_SPI_CS)
#define RDY_MASK  (1u << AEGIS_PIN_SPI_READY)
#define DON_MASK  (1u << AEGIS_PIN_SPI_DONE)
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
    uint32_t out_mask = SCK_MASK | MOSI_MASK | CS_MASK | RDY_MASK | DON_MASK;
    set_gpio_mask(out_mask);
    set_output_pins(out_mask);
    set_gpio_mask(MISO_MASK);
    set_input_pins(MISO_MASK);
    pin_low(SCK_MASK);
    pin_high(CS_MASK);
    pin_low(MOSI_MASK);
    pin_low(RDY_MASK);
    pin_low(DON_MASK);

    for (;;) {
        (void)pop_fifo1();
        pin_low(DON_MASK);
        uint32_t w1 = pop_fifo1();
        (void)pop_fifo1();
        uint32_t txn_id = w1 >> 16;
        uint32_t len = w1 & 0xFFFFu;
        uint32_t npay = (len + 3u) >> 2;
        uint32_t tx_words[PLAIN_PAYLOAD_WORDS];
        uint32_t rx_words[PLAIN_PAYLOAD_WORDS];
        volatile uint32_t *rx_zero = rx_words;
        uint32_t zero_words = npay > AEGIS_PAYLOAD_WORDS_MAX
            ? npay : AEGIS_PAYLOAD_WORDS_MAX;
        for (uint32_t i = 0; i < zero_words; i++) rx_zero[i] = 0;

        for (uint32_t i = 0; i < npay; i++) tx_words[i] = pop_fifo1();
        if (len) {
            pin_high(RDY_MASK);
            pin_low(CS_MASK);
            for (uint32_t i = 0; i < len; i++) {
                uint8_t tx_byte = (uint8_t)(tx_words[i >> 2] >> (8u * (i & 3u)));
                uint8_t rx_byte = spi_byte(tx_byte);
                rx_words[i >> 2] |= (uint32_t)rx_byte << (8u * (i & 3u));
            }
            pin_high(CS_MASK);
            pin_low(SCK_MASK);
            pin_low(MOSI_MASK);
            pin_low(RDY_MASK);
        }

        for (uint32_t i = 0; i < npay; i++) push_fifo3(rx_words[i]);
        push_fifo3((txn_id << 16) | (AEGIS_ST_OK << 8) | (len & 0xFFu));
        pin_high(DON_MASK);
    }
}
