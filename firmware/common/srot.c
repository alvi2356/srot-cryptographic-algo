/* =============================================================================
 * SROT (IoT-SC1) - stream cipher implementation
 *
 * S-box design (PRESENT-like 4x4 — identical to PRESENT cipher S-box):
 *   SROT_SBOX = {C,5,6,B,9,0,A,D,3,E,F,8,4,7,1,2}
 *   Differential Uniformity (DU) = 4   (verified: sbox_analysis.py)
 *   Nonlinearity (NL)             = 4   (verified: sbox_analysis.py)
 *   Algebraic degree              = 3   (maximum for 4-bit S-box)
 *   Fixed points                  = 0   (no input maps to itself)
 *   Opposite fixed points         = 1   (x=0xe -> 0x1; known PRESENT property)
 *   SAC avg deviation             = 0.125 (some bit pairs fully correlated; known)
 *   Bijection: yes (all 16 outputs distinct)
 *   Applied nibble-by-nibble to the 8-bit combined register output.
 *
 * LFSR feedback polynomial: x^64 + x^63 + x^61 + x^60 + 1
 *   Primitive over GF(2) -> full period 2^64-1 (no zero state).
 *   Tap positions (from MSB, 0-indexed): 0,1,3,4.
 *
 * NLFSR feedback (degree 3):
 *   fb = s[63] ^ s[61] ^ s[58]            <- linear terms
 *       ^ (s[32] & s[47])                 <- degree-2 term
 *       ^ (s[15] & s[25] & s[40])         <- degree-3 term (highest nonlinearity)
 *
 * Key schedule:
 *   LFSR  seed = key[0..7]  XOR iv[0..7]
 *   NLFSR seed = key[8..15] XOR iv[0..7] XOR 0xA5A5A5A5A5A5A5A5
 *   Both registers run 64 warm-up steps (output discarded) before keystream.
 *   Zero-state guard prevents degenerate all-zero registers.
 *
 * Keystream byte generation:
 *   Both registers are advanced one step, then 8 output bits are formed by
 *   XOR-folding both register states across 16-bit lanes and applying the
 *   S-box to each nibble of the resulting byte.
 * ============================================================================= */

static const uint8_t SROT_SBOX[16] = {0xC,0x5,0x6,0xB,0x9,0x0,0xA,0xD,
                                      0x3,0xE,0xF,0x8,0x4,0x7,0x1,0x2};

static uint64_t load_be64(const uint8_t *p) {
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) v = (v << 8) | p[i];
    return v;
}
static uint64_t lfsr_step(uint64_t s) {
    uint64_t fb = ((s >> 63) ^ (s >> 62) ^ (s >> 60) ^ (s >> 59)) & 1u;
    return (s << 1) | fb;
}
static uint64_t nlfsr_step(uint64_t s) {
    uint64_t fb = ((s >> 63) ^ (s >> 61) ^ (s >> 58)
                  ^ ((s >> 32) & (s >> 47))
                  ^ ((s >> 15) & (s >> 25) & (s >> 40))) & 1u;
    return (s << 1) | fb;
}

void srot_init(srot_ctx *c, const uint8_t key[16], const uint8_t iv[8]) {
    uint64_t k1 = load_be64(key), k2 = load_be64(key + 8), n = load_be64(iv);
    c->lfsr  = k1 ^ n;
    c->nlfsr = k2 ^ n ^ 0xA5A5A5A5A5A5A5A5ULL;
    if (c->lfsr  == 0) c->lfsr  = 0x0101010101010101ULL;
    if (c->nlfsr == 0) c->nlfsr = 0xFEFEFEFEFEFEFEFEULL;
    for (int i = 0; i < 64; i++) {            /* warm-up: 64 clocks, output discarded */
        c->lfsr  = lfsr_step(c->lfsr);
        c->nlfsr = nlfsr_step(c->nlfsr);
    }
}

uint8_t srot_next_byte(srot_ctx *c) {
    c->lfsr  = lfsr_step(c->lfsr);
    c->nlfsr = nlfsr_step(c->nlfsr);
    uint64_t l = c->lfsr, n = c->nlfsr;
    uint8_t mixed = (uint8_t)(l ^ (l >> 16) ^ (l >> 32) ^ (l >> 48)
                            ^ (n >> 8) ^ (n >> 24) ^ (n >> 40) ^ (n >> 56));
    return (uint8_t)((SROT_SBOX[mixed >> 4] << 4) | SROT_SBOX[mixed & 0xF]);
}

void srot_crypt(srot_ctx *c, const uint8_t *in, uint8_t *out, size_t len) {
    for (size_t i = 0; i < len; i++) out[i] = in[i] ^ srot_next_byte(c);
}
