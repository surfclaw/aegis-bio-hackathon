#include <stdint.h>
#include "bio.h"

#define REQUEST_LEVEL_EVENT FIFO_EVENT_MASK(0, 0)

void main(void) {
    set_event_mask(0);
    push_fifo2(event_status());

    while ((event_status() & REQUEST_LEVEL_EVENT) == 0) {
        wait_quantum();
    }
    push_fifo2(event_status());

    for (;;) {
        wait_quantum();
    }
}
