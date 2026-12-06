/* Self-contained SHA-256 + HMAC-SHA256 (no mbedTLS / no OS dependency).
 * Used as the MAC for BOTH ciphers, so the comparison isolates the cipher. */
#ifndef HMAC_SHA256_H
#define HMAC_SHA256_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef struct { uint32_t h[8]; uint8_t buf[64]; uint32_t buflen; uint64_t total; } sha256_ctx;

void convoy_sha256_init(sha256_ctx *c);
void convoy_sha256_update(sha256_ctx *c, const uint8_t *data, size_t n);
void convoy_sha256_final(sha256_ctx *c, uint8_t out[32]);
void convoy_hmac_sha256(const uint8_t *key, size_t klen, const uint8_t *msg, size_t n, uint8_t out[32]);

#ifdef __cplusplus
}
#endif
#endif
