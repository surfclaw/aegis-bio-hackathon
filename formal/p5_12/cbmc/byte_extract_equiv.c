/* P5.12: the masked byte extraction equals the original truncating one for
 * every 32-bit word and every index the firmware loops use (shift 0/8/16/24).
 * The original expression is evaluated here without --conversion-check
 * semantics mattering: both sides are compared as uint8_t values. */
#include <stdint.h>
uint32_t nondet_u32(void);
int main(void) {
    uint32_t word = nondet_u32(), i = nondet_u32();
    uint32_t shift = 8u * (i & 3u);
    uint8_t original = (uint8_t)(word >> shift);
    uint8_t masked = (uint8_t)((word >> shift) & 0xFFu);
    __CPROVER_assert(original == masked, "masked extraction equals truncation");
    __CPROVER_assert(shift <= 24u, "shift is one of 0, 8, 16, 24");
    return 0;
}
