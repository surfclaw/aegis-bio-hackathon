#include <stdint.h>
#include "bio.h"

void main(void) {
    set_event_bits(0x10u);
    uint32_t value = 0;
    uint32_t reads = 0;
    while (reads < 8u) {
        value = event_status();
        reads++;
        if (value & 0x10u) break;
    }
    push_fifo0(value);
    clear_event_bits(0x10u);
    push_fifo0(event_status());
    push_fifo0(reads);
    for (;;) wait_quantum();
}
