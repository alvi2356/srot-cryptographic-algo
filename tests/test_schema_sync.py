"""Fails if the JSON keys printed by the firmware and the CSV schema used by the collector drift apart."""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "collector"))
from schema import EVENTS

src = open(os.path.join(ROOT, "firmware/common/convoy_leader.h")).read() + open(os.path.join(ROOT, "firmware/common/convoy_follower.h")).read() \
    + open(os.path.join(ROOT, "firmware/common/convoy_common.h")).read()
bad = 0
for ev in EVENTS:
    i = src.find('\\"ev\\":\\"%s\\"' % ev)
    if i < 0:
        print(f"FAIL: firmware never emits event {ev}"); bad += 1; continue
    fmt = src[i:src.find(");", i)]
    keys = set(re.findall(r'\\"(\w+)\\":', fmt)) - {"ev", "src", "node"}
    want = set(EVENTS[ev])
    if keys != want:
        print(f"FAIL {ev}: firmware-only={sorted(keys - want)} schema-only={sorted(want - keys)}"); bad += 1
    else:
        print(f"ok   {ev}: {len(want)} fields identical in firmware and schema")

# ---- the format strings must also expand to VALID JSON (a stray quote would make the collector drop every row) ----
import json
MACROS = {"NODE_NAME": "car1", "FW_VERSION": "1.0"}
def c_format_string(text, start):
    """Concatenate adjacent C string literals / known macros starting at `start` (after 'snprintf(js, sizeof js,')."""
    out, i = "", start
    while True:
        while i < len(text) and text[i] in " \t\r\n": i += 1
        if text[i] == '"':
            j = i + 1
            while text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out += text[i + 1:j]; i = j + 1
        else:
            m = re.match(r"[A-Z_]+", text[i:])
            if m and m.group(0) in MACROS:
                out += MACROS[m.group(0)]; i += len(m.group(0))
            else:
                return out
evs = list(EVENTS) + ["JOIN", "CTL"]
for ev in evs:
    tag = '\\"ev\\":\\"%s\\"' % ev
    i, k = -1, -1
    for m_ in re.finditer(re.escape(tag), src):          # pick the occurrence that is the snprintf format itself
        kk = src.rfind("snprintf(", 0, m_.start())
        if kk >= 0 and m_.start() - kk < 120:
            i, k = m_.start(), kk; break
    if i < 0:
        print(f"FAIL {ev}: no snprintf builds this event"); bad += 1; continue
    start = src.find(",", src.find("sizeof", k)) + 1          # after "sizeof js,"
    fmt = c_format_string(src, start)
    fmt = fmt.replace('\\"', '"').replace("\\\\", "\\")
    fmt = re.sub(r"%l?[ud]", "1", fmt).replace("%s", "x")
    try:
        obj = json.loads(fmt)
        extra = set(obj) - {"ev", "src", "node"} - set(EVENTS.get(ev, []))
        print(f"ok   {ev}: expands to valid JSON" + (f" (extra keys {sorted(extra)})" if extra else ""))
    except Exception as e:
        print(f"FAIL {ev}: not valid JSON -> {e}\n     {fmt[:200]}"); bad += 1
sys.exit(1 if bad else 0)
