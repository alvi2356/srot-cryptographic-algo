// Car 3 - AES-128-CTR follower. Only the AES code is compiled in (so firmware size reflects AES alone).
#define NODE_NAME "car3"
#define CONVOY_HAS_SROT 0
#define CONVOY_HAS_AES  1
#define FOLLOWER_ALGO   ALGO_AES
#include "config.h"
#include "convoy_follower.h"

void setup() { follower_setup(); }
void loop()  { follower_loop(); }
