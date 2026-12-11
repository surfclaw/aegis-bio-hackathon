/* Freestanding stdint for the 32-bit CBMC model (the VM has no 32-bit libc headers). */
#ifndef AEGIS_CBMC_STDINT_H
#define AEGIS_CBMC_STDINT_H
typedef unsigned char uint8_t;
typedef unsigned short uint16_t;
typedef unsigned int uint32_t;
typedef signed int int32_t;
_Static_assert(sizeof(uint32_t) == 4 && sizeof(uint16_t) == 2, "widths");
#endif
