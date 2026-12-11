/* P5.13 timer lemma (CBMC, bit-precise, all 32-bit inputs).
 *
 * Counter: 30 bits, value c = (c0 + e) mod 2^30 after e elapsed counts
 * (pinned bio-sim RTL: logic [29:0] core_clk_count, +1 per aclk).
 * Firmware: deadline = t + n in uint32_t arithmetic, where t was read from
 * the counter; before(deadline) = (now - deadline) & 0x20000000.
 *
 * L1 (correctness inside the contract): for every counter value at the read,
 *    every n < 2^29 and every e < 2^29:  before() != 0  <=>  e < n.
 * L2 (liveness outside the contract): for ANY 32-bit deadline and any
 *    counter value there is e <= 2^29 with before() == 0, i.e. a wait can
 *    last at most 2^29 counts while the counter keeps counting.
 * L3 (deadline chains): deadlines of the form base - lag + k, with base read
 *    from the counter, behave like L1 with n = k - lag (unsigned wrap), as
 *    long as 0 <= k - lag < 2^29.
 * -DORIGINAL checks the pre-fix comparison instead; L1 must then FAIL.
 */
#include <stdint.h>
uint32_t nondet_u32(void);

static uint32_t before_fixed(uint32_t now, uint32_t deadline) {
    return (now - deadline) & 0x20000000u;
}
static uint32_t before_orig(uint32_t now, uint32_t deadline) {
    return (int32_t)(now - deadline) < 0;
}
#ifdef ORIGINAL
#define BEFORE before_orig
#else
#define BEFORE before_fixed
#endif

int main(void) {
    uint32_t t = nondet_u32() & 0x3FFFFFFFu;       /* counter value at the read */
    uint32_t n = nondet_u32(), e = nondet_u32();
    uint32_t now = (t + e) & 0x3FFFFFFFu;          /* counter value e counts later */

    if (n < 0x20000000u && e < 0x20000000u)
        __CPROVER_assert((BEFORE(now, t + n) != 0) == (e < n), "L1 before() <=> e < n");

    uint32_t any_deadline = nondet_u32();
    uint32_t d = (any_deadline - t) & 0x3FFFFFFFu; /* distance to the deadline mod 2^30 */
    uint32_t e2 = d <= 0x20000000u ? d : 0u;       /* witness: d counts, or already past */
    __CPROVER_assert(BEFORE((t + e2) & 0x3FFFFFFFu, any_deadline) == 0 && e2 <= 0x20000000u,
                     "L2 some e <= 2^29 ends the wait");

    uint32_t lag = nondet_u32(), k = nondet_u32();
    __CPROVER_assume(lag <= 4096u && k >= lag && k - lag < 0x20000000u);
    if (e < 0x20000000u)
        __CPROVER_assert((BEFORE(now, t - lag + k) != 0) == (e < k - lag), "L3 lagged base");
    return 0;
}
