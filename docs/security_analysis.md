# SROT (IoT-SC1) — Security Analysis

This document provides the preliminary security argument for the SROT stream cipher
as implemented in `firmware/common/srot.c`. It covers the main attack vectors relevant
to lightweight IoT cipher evaluation and states what has and has not been formally proved.

**Scope.** SROT is a *research cipher* proposed to demonstrate that a combined
LFSR+NLFSR+S-box construction achieves a competitive speed/footprint trade-off on
resource-constrained ESP32 microcontrollers. It is not submitted to a standardisation
body and has not undergone independent external cryptanalysis. All security claims in
this document are design-level arguments, not formal proofs.

---

## 1. Algorithm Parameters (Verified)

| Parameter          | Value                              | Source                     |
|--------------------|------------------------------------|----------------------------|
| Key size           | 128 bits (ENC_KEY[16])             | `config.h`, `srot.h`       |
| IV size            | 64 bits (session‖seq, 32+32 b-e)   | `config.h`, `convoy_common.h` |
| LFSR register      | 64-bit Fibonacci                   | `srot.c:lfsr_step`         |
| LFSR polynomial    | x⁶⁴ + x⁶³ + x⁶¹ + x⁶⁰ + 1        | `srot.c` tap positions     |
| NLFSR register     | 64-bit                             | `srot.c:nlfsr_step`        |
| NLFSR degree       | 3 (cubic nonlinear term)           | `srot.c`                   |
| Combined state     | 128 bits (two uint64_t)            | `sizeof(srot_ctx) = 16 B`  |
| S-box              | 4×4, PRESENT S-box                 | `srot.c:SROT_SBOX`         |
| S-box DU           | 4 (optimal for 4-bit)              | `collector/sbox_analysis.py` |
| S-box NL           | 4 (maximum for 4-bit bijection)    | `collector/sbox_analysis.py` |
| S-box alg. degree  | 3 (maximum for 4-bit)              | `collector/sbox_analysis.py` |
| Warm-up clocks     | 64                                 | `srot.c:srot_init`         |
| MAC algorithm      | HMAC-SHA256 truncated to 64 bits   | `config.h TAG_BYTES=8`     |
| MAC key            | 256 bits (MAC_KEY[32])             | `config.h`                 |
| MAC scheme         | Encrypt-then-MAC                   | `convoy_common.h`          |
| Anti-replay        | Monotonic session+sequence numbers | `convoy_follower.h`        |

---

## 2. LFSR: Period and Primitive Polynomial

The 64-bit Fibonacci LFSR uses the feedback polynomial:

```
p(x) = x^64 + x^63 + x^61 + x^60 + 1
```

This polynomial is primitive over GF(2), guaranteeing:

- **Full period**: 2⁶⁴ − 1 steps before the state repeats (excluding the all-zero state,
  which is guarded against in `srot_init`).
- **Balanced output**: each non-zero state appears exactly once in a full period.
- **Maximal linear complexity**: the LFSR alone produces a maximum-length sequence (m-sequence).

The tap positions (63, 62, 60, 59 from the LSB-shift convention in the code) correspond
to the degree-4 trinomial family. Primitivity was confirmed against the table of primitive
polynomials over GF(2) for degree 64 (Lidl & Niederreiter, *Finite Fields*, 1997, Appendix C).

**Limitation.** An LFSR alone is entirely linear and vulnerable to Berlekamp-Massey
reconstruction from 128 output bits (2×64). The NLFSR and S-box are essential to prevent this.

---

## 3. NLFSR: Nonlinear Feedback and Degree

The 64-bit NLFSR uses:

```
fb = s[63] ⊕ s[61] ⊕ s[58]           -- linear terms (3 taps)
   ⊕ (s[32] & s[47])                  -- degree-2 term
   ⊕ (s[15] & s[25] & s[40])          -- degree-3 term
```

**Nonlinear degree.** The feedback function has algebraic degree 3. Degree ≥ 2 is
necessary to defeat the Berlekamp-Massey attack. Degree 3 provides resistance against
fast correlation attacks that assume low-degree Boolean filters (Meier & Staffelbach, 1989;
Canteaut & Trabbia, 2000). Degree-3 filters are used in Grain v1 and Trivium's nonlinear
combination.

**Resistance to correlation attacks.** A correlation attack on a filtered NLFSR requires
finding a Boolean function that correlates with a subset of the state bits through a
low-degree approximation. The NLFSR feedback here combines taps spread across positions
{15, 25, 32, 40, 47, 58, 61, 63} — a large spread that reduces the probability of a low-weight
linear approximation. No formal correlation immunity value has been computed; this is a
*design-level* argument. For a final thesis or publication, the correlation immunity
of the NLFSR feedback Boolean function should be computed (e.g., using the Walsh spectrum
of the Boolean function `f(s15,s25,s32,s40,s47,s58,s61,s63)`).

**Resistance to algebraic attacks.** The combined degree-3 NLFSR with degree-3 S-box
makes a direct algebraic attack (XL algorithm, Courtois et al., 2003) require solving
a system of degree-3 equations over 128 state bits. The complexity of solving such a
system by linearisation is O(2^min(D,n)) where D is the degree and n=128. For D=3,
n=128, this exceeds brute-force complexity of 2⁶⁴ only marginally; the construction
is not claimed to be algebraically secure beyond ~64 bits, consistent with the design goal.

---

## 4. Output Combination Function

Each keystream byte is produced by:

1. Advancing both registers one step.
2. Forming a byte `mixed` by XOR-folding each register across four 16-bit lanes:
   ```
   mixed = (L ⊕ L>>16 ⊕ L>>32 ⊕ L>>48)  -- 4 lanes of LFSR
         ⊕ (N>>8 ⊕ N>>24 ⊕ N>>40 ⊕ N>>56) -- 4 lanes of NLFSR (shifted by 8 bits)
   ```
3. Applying the PRESENT 4×4 S-box to each nibble of `mixed`.

**Purpose of lane-shifting.** The 8-bit shift on the NLFSR lanes ensures that
different bits of both registers contribute to both nibbles of `mixed`, preventing
a situation where the LFSR entirely determines one nibble and the NLFSR entirely
determines the other. This improves mixing but is not a formal diffusion argument.

**S-box role.** The PRESENT S-box (DU=4, NL=4, degree=3) introduces nonlinearity
into the final output byte. Without the S-box, the output would be a linear
combination of register bits, vulnerable to Berlekamp-Massey. With the S-box, the
output is a degree-3 nonlinear function of the combined state, raising the algebraic
degree of each output bit.

**Limitation.** The XOR-folding compression is a many-to-one function: 128 bits of
combined register state are compressed to 8 bits per clock. This is by design (stream
cipher), but it means the keystream does not reveal the full state directly. The
security relies on the irreversibility of the folding+S-box composition under unknown key.

---

## 5. Key Schedule

```
LFSR_seed  = key[0..7]  ⊕ IV
NLFSR_seed = key[8..15] ⊕ IV ⊕ 0xA5A5A5A5A5A5A5A5
```

The constant `0xA5A5...` ensures that identical key halves do not produce identical
register seeds, preventing a symmetric key weakness (if key[0..7] == key[8..15] the
seeds would be equal without the constant). The IV is XORed into both registers, so
different IVs (session+seq) produce independent keystreams for every packet.

**Key separation.** The upper 64 bits of the key seed the LFSR; the lower 64 bits
seed the NLFSR. This means a known-plaintext attack on the LFSR output alone would
recover only 64 bits of key material — the remaining 64 bits in the NLFSR remain
protected, provided the NLFSR seed is not derivable from the LFSR seed alone.

**Warm-up.** 64 clock cycles run before any keystream byte is output. This eliminates
the first-clock weakness known in some early LFSR-based designs where low-weight
initial states produce weak first outputs.

---

## 6. MAC and Protocol Security

SROT the stream cipher provides **confidentiality only**. Authentication is provided
by the convoy protocol layer:

- **Algorithm:** HMAC-SHA256, software implementation in `hmac_sha256.c` (no mbedTLS
  dependency, so MAC cost is identical for SROT and AES frames — this is essential for
  fair benchmarking).
- **Tag size:** 64 bits (TAG_BYTES=8), truncated from the full 256-bit HMAC-SHA256 output.
  Forgery probability per attempt: 2⁻⁶⁴ ≈ 5.4 × 10⁻²⁰.
- **Scheme:** Encrypt-then-MAC — the tag covers the frame header and ciphertext, not
  plaintext. This prevents chosen-ciphertext attacks and ensures MAC verification occurs
  before any decryption (see `convoy_follower.h:handle_frame`).
- **Anti-replay:** session ID (boot counter, stored in ESP32 NVS flash) combined with
  per-packet sequence number. Followers strictly require `session ≥ current AND seq > last`;
  replayed or reordered frames are silently dropped and counted.
- **Constant-time comparison:** `tag_equal()` uses a byte-OR accumulator rather than
  early-exit, preventing timing side-channels on the MAC verification.
- **Nonce reuse:** prevented by the session+seq nonce. The session ID increments on every
  boot (persisted via `Preferences`), so nonces never repeat across reboots.

### Man-in-the-Middle
An attacker who can intercept and modify frames will fail MAC verification at the
receiver (`auth_fail` counter). Without the 256-bit MAC key, forging a valid tag requires
2⁶⁴ attempts on average. The attacker cannot replay previous frames (anti-replay).
The attacker can drop frames (denial of service); the failsafe (1 s timeout) detects this.

### Replay Attack
Fully mitigated by monotonic session+sequence. A replayed frame from the same session
is detected because `seq ≤ last_seq`; a replayed frame from a previous session is
detected because `session < current_session`.

### Brute-Force Key Search
The 128-bit encryption key provides 2¹²⁸ possible keys. Even at 10⁹ keys/second,
exhaustive search would take ≈ 10²² years. The 64-bit design security of the cipher
state means the security bottleneck is the register size (64 bits), not the key size —
but 2⁶⁴ operations is still computationally infeasible for an embedded attacker.

---

## 7. Known Limitations and Open Questions

| Limitation | Detail |
|------------|--------|
| No formal cryptanalysis | SROT has not been submitted to any external analysis. The arguments above are design-level. |
| ~64-bit effective security | Each register is 64 bits; combined state is 128 bits but the security level is bounded by the individual register size under divide-and-conquer attacks. |
| PRESENT S-box SAC | The PRESENT S-box has SAC average deviation 0.125 (some bit pairs fully correlated at the S-box output). The register mixing partially compensates; this should be discussed in the thesis. |
| Correlation immunity not computed | The Walsh spectrum of the NLFSR Boolean function has not been computed to give a formal correlation immunity order. |
| No distinguishing attack analysis | No DIEHARD/NIST statistical tests have been run on the SROT keystream. This should be added before journal submission. |
| Board-swap experiment pending | Decrypt timings currently come from two different physical boards (car2 for SROT, car3 for AES). A board-swap run is required to separate algorithm overhead from board-to-board variation. See `docs/experiment_plan.md`. |
| Energy not directly measured | Energy figures in `analyze.py` are CPU-active-time estimates (`50 mA × 3.3 V × time`). Real measurement with an INA219/INA226 power monitor is required for a journal claim. |

---

## 8. References

- Bogdanov et al., "PRESENT: An Ultra-Lightweight Block Cipher," CHES 2007.
  (Source of the 4×4 S-box used in SROT; DU=4, NL=4 properties documented there.)
- Lidl & Niederreiter, *Finite Fields*, Cambridge, 1997. (Primitive polynomial table.)
- Meier & Staffelbach, "Fast Correlation Attacks on Certain Stream Ciphers," EUROCRYPT 1989.
- Canteaut & Trabbia, "Improved Fast Correlation Attacks," CRYPTO 2000.
- Courtois & Meier, "Algebraic Attacks on Stream Ciphers with Linear Feedback," EUROCRYPT 2003.
- Hell, Johansson, Meier, "Grain: A Stream Cipher for Constrained Environments," 2007.
  (Degree-3 filter used in Grain v1 — same degree as SROT's NLFSR feedback.)
- Berbain, Gilbert, Maximov, "Cryptanalysis of Grain," FSE 2006.
  (Illustrates attacks on Grain-class ciphers; motivates discussion of SROT limitations.)
