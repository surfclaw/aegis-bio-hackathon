#include <stdint.h>
#include "bio.h"

void main(void) {
    set_event_bits(0x10u);
    push_fifo0(event_status());
    clear_event_bits(0x10u);
    push_fifo0(event_status());
    for (;;) wait_quantum();
}
