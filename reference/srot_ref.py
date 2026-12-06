"""SROT reference implementation (pure Python) - the specification the C/ESP32 code is verified against.
Fibonacci LFSR (64b) + NLFSR (64b) + 4x4 S-box. 128-bit key, 64-bit IV.
Research cipher, NOT formally cryptanalysed. No authentication here - pair with a MAC."""

SBOX = [0xC,0x5,0x6,0xB,0x9,0x0,0xA,0xD,0x3,0xE,0xF,0x8,0x4,0x7,0x1,0x2]
M64 = (1 << 64) - 1

def _lfsr(s):
    fb = ((s >> 63) ^ (s >> 62) ^ (s >> 60) ^ (s >> 59)) & 1
    return ((s << 1) | fb) & M64

def _nlfsr(s):
    b = lambda i: (s >> i) & 1
    fb = b(63) ^ b(61) ^ b(58) ^ (b(32) & b(47)) ^ (b(15) & b(25) & b(40))
    return ((s << 1) | fb) & M64

class Srot:
    def __init__(self, key: bytes, iv: bytes):
        assert len(key) == 16 and len(iv) == 8
        k1, k2, n = (int.from_bytes(key[:8], 'big'), int.from_bytes(key[8:], 'big'),
                     int.from_bytes(iv, 'big'))
        self.l = (k1 ^ n) & M64
        self.n = (k2 ^ n ^ 0xA5A5A5A5A5A5A5A5) & M64
        if self.l == 0: self.l = 0x0101010101010101
        if self.n == 0: self.n = 0xFEFEFEFEFEFEFEFE
        for _ in range(64):
            self.l, self.n = _lfsr(self.l), _nlfsr(self.n)

    def next_byte(self):
        self.l, self.n = _lfsr(self.l), _nlfsr(self.n)
        l, n = self.l, self.n
        mixed = (l ^ (l >> 16) ^ (l >> 32) ^ (l >> 48) ^ (n >> 8) ^ (n >> 24) ^ (n >> 40) ^ (n >> 56)) & 0xFF
        return (SBOX[mixed >> 4] << 4) | SBOX[mixed & 0xF]

    def crypt(self, data: bytes) -> bytes:
        return bytes(b ^ self.next_byte() for b in data)
