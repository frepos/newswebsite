"""Who really reported it? Wire credits and rewritten text count once toward independence."""
import re
from .textproc import words, jaccard

WIRES = {"Reuters": "Reuters", "Associated Press": "AP", "AP News": "AP", "AFP": "AFP", "Agence France-Presse": "AFP"}
WIRE_RX = re.compile(r"\b(reuters|associated press|afp|agence france-presse)\b|\(ap\)", re.I)

def wire_of(a):
    if a["src"] in WIRES: return WIRES[a["src"]]
    m = WIRE_RX.search(a["summ"][:200] + " " + a["title"])
    if not m: return None
    g = m.group(0).lower(); return "Reuters" if "reuters" in g else "AFP" if ("afp" in g or "france" in g) else "AP"

def repeats(members):
    """members sorted by time. Returns (flags, origins, independent_outlet_count); flag True = repeats earlier coverage."""
    seen_t, seen_s, seen_o, flags, origins = [], [], set(), [], []
    for a in members:
        ts, ss, o = set(words(a["title"])), set(words(a["summ"])[:30]), wire_of(a)
        d = any(jaccard(ts, s) >= .6 for s in seen_t) or (len(ss) >= 8 and any(jaccard(ss, s) >= .5 for s in seen_s)) or bool(o and o in seen_o)
        if o: seen_o.add(o)
        flags.append(d); origins.append(o); seen_t.append(ts); seen_s.append(ss)
    return flags, origins, len({a["src"] for a, d in zip(members, flags) if not d}) or 1
