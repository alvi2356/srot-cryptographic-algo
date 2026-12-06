/* =============================================================================
 * SROT - IoT Stream Cipher (IoT-SC1)
 * =============================================================================
 * Design: Fibonacci LFSR (64-bit) + NLFSR (64-bit) + PRESENT-like 4x4 S-box
 *
 * Verified parameters (see collector/sbox_analysis.py for computed values):
 *   Key size    : 128 bits  (ENC_KEY[16])
 *   IV size     : 64 bits   (session||seq, 32+32 big-endian)
 *   LFSR        : 64-bit Fibonacci, primitive polynomial x^64+x^63+x^61+x^60+1
 *                 (taps at bit positions 63,62,60,59)
 *   NLFSR       : 64-bit, nonlinear feedback degree 3
 *                 fb = s[63]^s[61]^s[58] ^ (s[32]&s[47]) ^ (s[15]&s[25]&s[40])
 *   S-box       : 4x4 nibble substitution (DU=4, NL=4, algebraic degree=3,
 *                 0 fixed points, SAC avg deviation=0.125 - all verified by
 *                 collector/sbox_analysis.py; S-box is identical to PRESENT)
 *   Warm-up     : 64 clock cycles before keystream output
 *   State size  : 128 bits (two uint64_t -> sizeof(srot_ctx) = 16 bytes)
 *   MAC         : HMAC-SHA256 truncated to 64 bits (TAG_BYTES=8), Encrypt-then-MAC
 *   Security    : ~64-bit equivalent (limited by LFSR/NLFSR individual register size)
 *                 NOT formally cryptanalysed. NOT for production use.
 *
 * Authentication is NOT part of this module.
 * Always pair with a MAC (see convoy_common.h -> mac_compute / tag_equal).
 * ============================================================================= */
#ifndef SROT_H
#define SROT_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

#define SROT_KEY_BYTES 16
#define SROT_IV_BYTES  8

typedef struct { uint64_t lfsr; uint64_t nlfsr; } srot_ctx;

void    srot_init(srot_ctx *c, const uint8_t key[SROT_KEY_BYTES], const uint8_t iv[SROT_IV_BYTES]);
uint8_t srot_next_byte(srot_ctx *c);
void    srot_crypt(srot_ctx *c, const uint8_t *in, uint8_t *out, size_t len);

#ifdef __cplusplus
}
#endif
#endif
