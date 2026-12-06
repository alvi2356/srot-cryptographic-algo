// Car 1 - LEADER (soft-AP "Rolling"). Sends every command twice: SROT frame + AES-128-CTR frame.
#define NODE_NAME "car1"
#define CONVOY_HAS_SROT 1
#define CONVOY_HAS_AES  1
#include "config.h"
#include "convoy_leader.h"

void setup() { leader_setup(); }
void loop()  { leader_loop(); }
