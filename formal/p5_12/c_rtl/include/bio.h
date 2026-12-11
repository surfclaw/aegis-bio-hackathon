/* P5.12 native execution model of the BIO core interface: the unmodified
 * firmware source is compiled for the build machine and fed request words
 * from stdin (one hex word per line). Replaces sw/include/bio.h for this
 * test only. Environment: every input pin reads 0 (cancel never asserted),
 * the clock advances by one quantum per read, result pushes never block.
 * Output lines:  R <hex>  result word pushed
 *                P        a bus pin of this worker changed level
 *                L        bad-magic latch reached (first idle quantum); exit
 *                E <n>    request bank empty after n words; exit
 */
#ifndef BIO_H
#define BIO_H
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "aegis_regs.h"

#ifdef CHAN_SPI
#define WATCH ((1u << AEGIS_PIN_SPI_SCK) | (1u << AEGIS_PIN_SPI_MOSI) | (1u << AEGIS_PIN_SPI_CS))
#define REQ_BANK 1
#define RES_BANK 3
#else
#define WATCH (1u << AEGIS_PIN_UART_TX)
#define REQ_BANK 0
#define RES_BANK 2
#endif

static uint32_t g_mask, g_pins, g_t, g_pops, g_waits;

static uint32_t h_pop(int bank) {
    unsigned w;
    if (bank != REQ_BANK) { printf("BAD_BANK pop %d\n", bank); exit(3); }
    if (scanf("%x", &w) != 1) { printf("E %u\n", g_pops); exit(0); }
    g_pops++; g_waits = 0;
    return w;
}
static void h_push(int bank, uint32_t v) {
    if (bank != RES_BANK) { printf("BAD_BANK push %d\n", bank); exit(3); }
    printf("R %08x\n", v);
}
static void h_pins(uint32_t newv) {
    if (g_pops && ((newv ^ g_pins) & WATCH)) printf("P\n"); /* start-up idle levels are not reported */
    g_pins = newv;
}
static inline uint32_t pop_fifo0(void) { return h_pop(0); }
static inline uint32_t pop_fifo1(void) { return h_pop(1); }
static inline uint32_t pop_fifo2(void) { return h_pop(2); }
static inline uint32_t pop_fifo3(void) { return h_pop(3); }
static inline void push_fifo0(uint32_t v) { h_push(0, v); }
static inline void push_fifo1(uint32_t v) { h_push(1, v); }
static inline void push_fifo2(uint32_t v) { h_push(2, v); }
static inline void push_fifo3(uint32_t v) { h_push(3, v); }
static inline void set_gpio_mask(uint32_t mask) { g_mask = mask; }
static inline void set_gpio_pins(uint32_t val) { h_pins(g_pins | (val & g_mask)); }
static inline void clear_gpio_pins_n(uint32_t val_n) { h_pins(g_pins & (val_n | ~g_mask)); }
static inline void set_output_pins(uint32_t val) { (void)val; }
static inline void set_input_pins(uint32_t val) { (void)val; }
static inline uint32_t read_gpio_pins(void) { return 0; }
/* Only reached without a pending pop in the bad-magic latch (cancel reads 0). */
static inline void wait_quantum(void) { if (++g_waits == 4) { printf("L\n"); exit(0); } }
#ifdef WRAP30_T0
/* Clock-wrap experiment: the real counter is 30 bits (x31 & 0x3FFFFFFF).
 * Starts at WRAP30_T0, advances 64 per read. A wait that outlasts 2^26
 * reads is reported as a hang. */
static uint32_t g_reads;
static inline uint32_t aclk_counter(void) {
    if (!g_t) g_t = WRAP30_T0;
    if (++g_reads == (1u << 26)) { printf("HANG t=%08x\n", g_t & 0x3FFFFFFFu); exit(0); }
    g_t += 64u; return g_t & 0x3FFFFFFFu;
}
#else
static inline uint32_t aclk_counter(void) { g_t += 1u << 21; return g_t; }
#endif
#endif
