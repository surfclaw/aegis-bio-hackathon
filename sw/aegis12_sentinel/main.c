#include <stdint.h>
#include "bio.h"
#include "aegis_regs.h"

#define D_REQ 400000u
#define D_RES 400000u
#define ALARM_MASK (1u << AEGIS_PIN_ALARM)
#define CODE0_MASK (1u << AEGIS_PIN_ALARM_CODE0)
#define CODE1_MASK (1u << AEGIS_PIN_ALARM_CODE1)
#define CODE2_MASK (1u << AEGIS_PIN_ALARM_CODE2)
#define OUTPUT_MASK (ALARM_MASK | CODE0_MASK | CODE1_MASK | CODE2_MASK)
#define REQ_U FIFO_EVENT_MASK(0, 0)
#define REQ_S FIFO_EVENT_MASK(1, 0)
#define RES_U FIFO_EVENT_MASK(2, 0)
#define RES_S FIFO_EVENT_MASK(3, 0)

static uint32_t elapsed(uint32_t now, uint32_t start) {
    return (now - start) & 0x3FFFFFFFu;
}

static void latch_alarm(uint32_t code) {
    uint32_t pins = ((code & 1u) ? CODE0_MASK : 0) |
                    ((code & 2u) ? CODE1_MASK : 0) |
                    ((code & 4u) ? CODE2_MASK : 0);
    set_gpio_pins(pins | ALARM_MASK);
}

void main(void) {
    uint32_t req_u_start = 0;
    uint32_t req_s_start = 0;
    uint32_t res_u_start = 0;
    uint32_t res_s_start = 0;
    uint32_t req_u_active = 0;
    uint32_t req_s_active = 0;
    uint32_t res_u_active = 0;
    uint32_t res_s_active = 0;
    uint32_t alarm_code = 0;

    set_event_mask(0);
    set_gpio_mask(OUTPUT_MASK);
    set_output_pins(OUTPUT_MASK);
    clear_gpio_pins_n(0);

    for (;;) {
        uint32_t now = aclk_counter();
        uint32_t events = event_status();

#ifndef SENTINEL_MUT_NO_STALL
        if (events & REQ_U) {
            if (!req_u_active) req_u_start = now;
            req_u_active = 1;
        } else {
            req_u_active = 0;
        }
        if (events & REQ_S) {
            if (!req_s_active) req_s_start = now;
            req_s_active = 1;
        } else {
            req_s_active = 0;
        }
#else
        req_u_active = 0;
        req_s_active = 0;
#endif
        if (events & RES_U) {
            if (!res_u_active) res_u_start = now;
            res_u_active = 1;
        } else {
            res_u_active = 0;
        }
        if (events & RES_S) {
            if (!res_s_active) res_s_start = now;
            res_s_active = 1;
        } else {
            res_s_active = 0;
        }

        if (alarm_code == 0) {
#ifndef SENTINEL_MUT_NO_STALL
            if (req_u_active && elapsed(now, req_u_start) >= D_REQ) {
                alarm_code = 1;
            } else if (req_s_active && elapsed(now, req_s_start) >= D_REQ) {
                alarm_code = 2;
            }
#else
            if (0) {
                alarm_code = 1;
            } else if (0) {
                alarm_code = 2;
            }
#endif
            if (alarm_code == 0 && res_u_active && elapsed(now, res_u_start) >= D_RES) {
                alarm_code = 3;
            } else if (alarm_code == 0 && res_s_active && elapsed(now, res_s_start) >= D_RES) {
                alarm_code = 4;
            }
            if (alarm_code != 0) latch_alarm(alarm_code);
        }
        wait_quantum();
    }
}
