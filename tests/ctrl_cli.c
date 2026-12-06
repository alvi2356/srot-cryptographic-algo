#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../firmware/common/convoy_ctrl.h"
int main(int argc, char **argv) {
    if (argc != 4) return 9;
    uint8_t key[64]; size_t kn = strlen(argv[1]) / 2;
    for (size_t i = 0; i < kn; i++) { unsigned v; sscanf(argv[1] + 2*i, "%2x", &v); key[i] = (uint8_t)v; }
    static char buf[1024]; strncpy(buf, argv[3], sizeof buf - 1);
    convoy_ctrl_msg m; memset(&m, 0, sizeof m);
    convoy_ctrl_status st = convoy_ctrl_parse(buf, key, kn, strtoull(argv[2], NULL, 10), &m);
    static const char *names[] = {"OK","BAD_FORMAT","BAD_TAG","REPLAY","BAD_VERB","BAD_ARG"};
    printf("%s %s %d %llu\n", names[st], st == CONVOY_CTRL_OK ? m.verb : "-", m.arg, m.counter);
    return 0;
}
