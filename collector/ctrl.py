"""Signed control messages (dashboard -> leader). Format and rules mirror firmware/common/convoy_ctrl.c.
    CTRL|<counter>|<VERB>|<arg>|<tag>      tag = first 8 bytes of HMAC-SHA256(MAC_KEY, "CTRL|<counter>|<VERB>|<arg>") as hex
The MAC key is read straight from firmware/common/config.h so firmware and dashboard can never disagree."""
import hashlib, hmac, os, re, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "..", "firmware", "common", "config.h")

VERBS = {          # verb -> (min, max) allowed argument
    "MODE": (0, 1), "DRIVE": (0, 4), "SPEED": (0, 255), "RATE": (1, 50), "TX": (0, 1), "STOP": (0, 0),
}


def load_mac_key(path=DEFAULT_CONFIG):
    text = open(path).read()
    m = re.search(r"MAC_KEY\[32\]\s*=\s*\{([^}]*)\}", text)
    if not m:
        raise ValueError(f"MAC_KEY[32] not found in {path}")
    key = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", m.group(1)))
    if len(key) != 32:
        raise ValueError(f"MAC_KEY must have 32 bytes, found {len(key)}")
    return key


def tag_for(key, message: str) -> str:
    return hmac.new(key, message.encode(), hashlib.sha256).digest()[:8].hex()


def build(key, counter: int, verb: str, arg: int = 0) -> bytes:
    if verb not in VERBS:
        raise ValueError(f"unknown verb {verb}")
    lo, hi = VERBS[verb]
    if not (lo <= int(arg) <= hi):
        raise ValueError(f"{verb} argument must be {lo}..{hi}")
    msg = f"CTRL|{int(counter)}|{verb}|{int(arg)}"
    return (msg + "|" + tag_for(key, msg)).encode()


def verify(key, frame: bytes, last_counter=0):
    """Python twin of convoy_ctrl_parse (used by the simulator). Returns (status, verb, arg, counter)."""
    s = frame.decode("utf-8", "replace")
    if not s.startswith("CTRL|"):
        return "BAD_FORMAT", None, None, None
    head, sep, tag = s.rpartition("|")
    if not sep or len(tag) != 16 or head.count("|") < 2:
        return "BAD_FORMAT", None, None, None
    if not hmac.compare_digest(tag_for(key, head), tag):
        return "BAD_TAG", None, None, None
    parts = head.split("|")
    try:
        counter = int(parts[1]); verb = parts[2]; arg = int(parts[3]) if len(parts) > 3 else 0
    except ValueError:
        return "BAD_FORMAT", None, None, None
    if counter <= last_counter:
        return "REPLAY", None, None, None
    if verb not in VERBS:
        return "BAD_VERB", None, None, None
    lo, hi = VERBS[verb]
    if not (lo <= arg <= hi):
        return "BAD_ARG", None, None, None
    return "OK", verb, arg, counter


class CounterSource:
    """Strictly increasing counters (epoch milliseconds), safe across threads and restarts."""
    def __init__(self):
        self.last = 0
        self.lock = threading.Lock()

    def next(self):
        with self.lock:
            self.last = max(self.last + 1, int(time.time() * 1000))
            return self.last
