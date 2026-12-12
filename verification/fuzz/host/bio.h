// Host-compilable drop-in replacement for sw/include/bio.h (P5.17 fuzz harness).
// Same API surface, no RISC-V asm. Semantics modelled after the bio-sim
// contract; this is a HOST MODEL, not BaoChip execution evidence.
#ifndef BIO_H
#define BIO_H
#include <stdint.h>

uint32_t pop_fifo0(void);
uint32_t pop_fifo1(void);
uint32_t pop_fifo2(void);
uint32_t pop_fifo3(void);
void push_fifo0(uint32_t tx);
void push_fifo1(uint32_t tx);
void push_fifo2(uint32_t tx);
void push_fifo3(uint32_t tx);
void set_gpio_mask(uint32_t mask);
uint32_t get_gpio_mask(void);
void write_gpio_pins(uint32_t val);
uint32_t read_gpio_pins(void);
void set_gpio_pins(uint32_t val);
void clear_gpio_pins_n(uint32_t val_n);
void set_output_pins(uint32_t val);
void set_input_pins(uint32_t val);
void wait_quantum(void);
uint32_t event_status(void);
void set_event_mask(uint32_t mask);
void set_event_bits(uint32_t mask);
void clear_event_bits(uint32_t mask);
uint32_t aclk_counter(void);

// harness control interface (host only)
void sim_cfg(uint32_t init_time, uint32_t counter32, uint32_t auth_mask, int rx_pin, int miso_pin, uint32_t time_step);
void sim_feed_fifo(int bank, const uint32_t *words, int n);
void sim_rx(uint32_t start_delay, const uint8_t *bytes, uint32_t nbytes, uint32_t bit_period, uint32_t stop_bad_mask);
void sim_miso(const uint8_t *bytes, uint32_t nbytes);
int sim_out_len(int bank);
uint32_t sim_out(int bank, int i);
int sim_tr_len(void);
void sim_tr(int i, uint32_t *t, int *pin, int *lvl);
int sim_end_code(void);
int sim_violation(void);
uint32_t sim_violation_arg(void);
uint32_t sim_now(void);
int sim_run_fw(void (*entry)(void));
void sim_cancel_at(uint32_t t);
void sim_set_cancel_pin(int pin);

#endif
