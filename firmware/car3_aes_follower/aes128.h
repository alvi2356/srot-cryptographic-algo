/* Compact portable software AES-128 (encrypt direction only) + CTR mode.
 * Used so SROT is compared against a *software* AES of similar style.
 * (The ESP32 also has an AES hardware accelerator: see AES_USE_HARDWARE in config.h.) */
#ifndef AES128_H
#define AES128_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct { uint8_t rk[176]; } aes128_ctx;

void convoy_aes128_init(aes128_ctx *c, const uint8_t key[16]);
/* counter_block: 16 bytes = 8-byte nonce || 8-byte big-endian block counter (starts at 0).
 * The block is incremented in place. */
void convoy_aes128_ctr_crypt(const aes128_ctx *c, uint8_t counter_block[16],
                      const uint8_t *in, uint8_t *out, size_t len);

#ifdef __cplusplus
}
#endif
#endif
