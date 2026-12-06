#include "convoy_ctrl.h"
#include "hmac_sha256.h"
#include <string.h>
#include <stdlib.h>

static int in_range(int v, int lo, int hi) { return v >= lo && v <= hi; }

convoy_ctrl_status convoy_ctrl_parse(char *buf, const uint8_t *key, size_t klen,
                                     unsigned long long last_counter, convoy_ctrl_msg *out) {
    if (strncmp(buf, "CTRL|", 5) != 0) return CONVOY_CTRL_BAD_FORMAT;
    char *bar = strrchr(buf, '|');
    if (!bar || bar <= buf + 4 || strlen(bar + 1) != 16) return CONVOY_CTRL_BAD_FORMAT;

    uint8_t full[32];
    convoy_hmac_sha256(key, klen, (const uint8_t *)buf, (size_t)(bar - buf), full);
    static const char hexd[] = "0123456789abcdef";
    uint8_t diff = 0;                                              /* constant-time comparison */
    for (int i = 0; i < 8; i++) {
        diff |= (uint8_t)((uint8_t)hexd[full[i] >> 4]  ^ (uint8_t)bar[1 + 2 * i]);
        diff |= (uint8_t)((uint8_t)hexd[full[i] & 15] ^ (uint8_t)bar[2 + 2 * i]);
    }
    if (diff) return CONVOY_CTRL_BAD_TAG;                          /* nothing below runs for unauthenticated data */

    *bar = 0;
    char *save = NULL;
    char *t0 = strtok_r(buf, "|", &save);
    char *cnt = strtok_r(NULL, "|", &save);
    char *verb = strtok_r(NULL, "|", &save);
    char *arg = strtok_r(NULL, "|", &save);
    if (!t0 || !cnt || !verb || strlen(verb) >= sizeof(out->verb)) return CONVOY_CTRL_BAD_FORMAT;

    char *end = NULL;
    unsigned long long counter = strtoull(cnt, &end, 10);
    if (end == cnt || *end != 0) return CONVOY_CTRL_BAD_FORMAT;
    if (counter <= last_counter) return CONVOY_CTRL_REPLAY;

    int a = 0;
    if (arg) { a = (int)strtol(arg, &end, 10); if (end == arg || *end != 0) return CONVOY_CTRL_BAD_ARG; }

    if      (!strcmp(verb, "MODE"))  { if (!arg || !in_range(a, 0, 1))   return CONVOY_CTRL_BAD_ARG; }
    else if (!strcmp(verb, "DRIVE")) { if (!arg || !in_range(a, 0, 4))   return CONVOY_CTRL_BAD_ARG; }
    else if (!strcmp(verb, "SPEED")) { if (!arg || !in_range(a, 0, 255)) return CONVOY_CTRL_BAD_ARG; }
    else if (!strcmp(verb, "RATE"))  { if (!arg || !in_range(a, 1, 50))  return CONVOY_CTRL_BAD_ARG; }
    else if (!strcmp(verb, "TX"))    { if (!arg || !in_range(a, 0, 1))   return CONVOY_CTRL_BAD_ARG; }
    else if (!strcmp(verb, "STOP"))  { a = 0; }
    else return CONVOY_CTRL_BAD_VERB;

    strcpy(out->verb, verb); out->arg = a; out->counter = counter;
    return CONVOY_CTRL_OK;
}
