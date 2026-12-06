/* Authenticated control-message parser (PC dashboard -> leader).
 * Wire format (ASCII):  CTRL|<counter>|<VERB>|<arg>|<16 hex chars>
 * tag = first 8 bytes of HMAC-SHA256(MAC_KEY, "CTRL|<counter>|<VERB>|<arg>") in lowercase hex.
 * Checked in this order: format -> tag (constant time) -> counter must be strictly newer (anti-replay) -> verb/argument range. */
#ifndef CONVOY_CTRL_H
#define CONVOY_CTRL_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif

typedef enum { CONVOY_CTRL_OK = 0, CONVOY_CTRL_BAD_FORMAT, CONVOY_CTRL_BAD_TAG, CONVOY_CTRL_REPLAY,
               CONVOY_CTRL_BAD_VERB, CONVOY_CTRL_BAD_ARG } convoy_ctrl_status;

typedef struct { char verb[12]; int arg; unsigned long long counter; } convoy_ctrl_msg;

/* buf is modified (tokenised). On CONVOY_CTRL_OK, *out is filled. */
convoy_ctrl_status convoy_ctrl_parse(char *buf, const uint8_t *key, size_t klen,
                                     unsigned long long last_counter, convoy_ctrl_msg *out);

#ifdef __cplusplus
}
#endif
#endif
