#pragma once
#include <stdint.h>
#include <stddef.h>
typedef struct { uint32_t x[68]; } mbedtls_aes_context;
void mbedtls_aes_init(mbedtls_aes_context*);
int mbedtls_aes_setkey_enc(mbedtls_aes_context*, const unsigned char*, unsigned);
int mbedtls_aes_crypt_ctr(mbedtls_aes_context*, size_t, size_t*, unsigned char[16], unsigned char[16], const unsigned char*, unsigned char*);
