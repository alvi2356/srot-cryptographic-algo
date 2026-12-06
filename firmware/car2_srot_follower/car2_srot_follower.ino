// Car 2 - SROT follower. Only the SROT code is compiled in (so firmware size reflects SROT alone).
#define NODE_NAME "car2"
#define CONVOY_HAS_SROT 1
#define CONVOY_HAS_AES  0
#define FOLLOWER_ALGO   ALGO_SROT
#include "config.h"
#include "convoy_follower.h"

void setup() { follower_setup(); }
void loop()  { follower_loop(); }
