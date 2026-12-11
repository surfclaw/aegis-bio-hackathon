/* P5.11 four-core occupancy probe: the fourth BIO core toggles one spare
 * pin and touches no FIFO bank. It has no role in the AEGIS contract. */
#include <stdint.h>
#include "bio.h"

#define BEAT_MASK (1u << 25)

void main(void) {
    set_gpio_mask(BEAT_MASK);
    set_output_pins(BEAT_MASK);
    for (;;) {
        for (int i = 0; i < 64; i++) set_gpio_pins(BEAT_MASK);
        for (int i = 0; i < 64; i++) clear_gpio_pins_n(~BEAT_MASK);
    }
}
