"""Lexical event groups with headline coherence and a bounded publication span."""
import math
import re
from collections import Counter, defaultdict
from .textproc import vectorize, words

WINDOW = 36 * 3600
VERSION = "headline-coherent-v1"

def _norm(c): return math.sqrt(sum(x * x for x in c.values())) or 1.0

def cluster(arts, assign_t=.30, merge_t=.50, ent_weight=1.0, mix=.5, rare_t=.32, with_vectors=False, window=WINDOW,
            headline_t=.15, min_shared_words=2):
    """Return a list of clusters (lists of indices into arts); with_vectors=True also returns the article vectors."""
    vec = vectorize(arts, ent_weight)
    # Independent title evidence: a name in background text must not join events.
    headlines = [{k: w for k, w in v.items() if w > 0} for v in
                 vectorize([dict(title=a["title"], summ="") for a in arts], ent_weight=0)]
    title_words = [words(a["title"]) for a in arts]
    # Sentence-case text distinguishes event words from names such as California/Newsom.
    # This is lexical evidence, not named-entity recognition or a semantic claim.
    lowercase = [{t for t in words(" ".join(re.findall(
        r"\b[a-z][a-z'-]{2,}\b", a["title"] + " " + a.get("summ", ""))))} for a in arts]
    compatible = {}
    def event_evidence(keys, i, j):
        # Title-case-only feeds provide no case evidence; use the other report.
        common = lowercase[i] & lowercase[j] if lowercase[i] and lowercase[j] else lowercase[i] | lowercase[j]
        return any(k.startswith("n:") or k[2:] in common for k in keys)
    def supports(i, j):
        key = (min(i, j), max(i, j))
        if key not in compatible:
            shared = headlines[i].keys() & headlines[j].keys()
            short = min(len(headlines[i]), len(headlines[j]))
            # Very short headings must match all their words, not just a region.
            direct = (len(shared) >= min_shared_words and
                      (title_words[i] == title_words[j] or event_evidence(shared, i, j)) and
                      sum(headlines[i][k] * headlines[j][k] for k in shared) >= headline_t)
            # Different headlines may describe one event. Both must have event
            # words corroborated by the other's excerpt; common boilerplate is insufficient.
            left, right = headlines[i].keys() & vec[j].keys(), headlines[j].keys() & vec[i].keys()
            corroborated = (short > 3 and len(left) >= min_shared_words and len(right) >= min_shared_words and
                            event_evidence(left, i, j) and event_evidence(right, i, j) and
                            sum(w * vec[j].get(k, 0) for k, w in vec[i].items()) >= assign_t)
            compatible[key] = (short > 3 or len(shared) == short) and (direct or corroborated)
        return compatible[key]
    def coherent(members):
        # Each report needs direct support from a strict majority of the others.
        # One bridge cannot join events; a different but corroborated headline can.
        required = (len(members) + 1) // 2
        return len(members) < 2 or all(sum(supports(i, j) for j in members if i != j) >= required for i in members)
    def fits(a, b):
        return (max(a["last"], b["last"]) - min(a["first"], b["first"]) <= window and
                coherent(a["m"] + b["m"]))
    order = sorted(range(len(arts)), key=lambda i: (arts[i]["pub"], arts[i]["title"], arts[i].get("summ", "")))
    cl = []                                   # {m:[idx], cent:{}, norm, last, first}
    aidx = defaultdict(list)                  # key -> [(article, weight)]
    cidx = defaultdict(set)                   # key -> {cluster}
    owner = {}
    for i in order:
        v, near, cdot = vec[i], defaultdict(float), defaultdict(float)
        for k, w in v.items():
            for j, wj in aidx[k]: near[j] += w * wj
            for ci in cidx[k]: cdot[ci] += w * cl[ci]["cent"][k]
        best_member = defaultdict(float)
        for j, d in near.items(): best_member[owner[j]] = max(best_member[owner[j]], d)
        best, bs = None, 0
        for ci, d in cdot.items():
            c = cl[ci]
            if arts[i]["pub"] - c["first"] > window: continue
            s = mix * d / c["norm"] + (1 - mix) * best_member[ci]
            if s >= assign_t and s > bs and coherent(c["m"] + [i]): best, bs = ci, s
        if best is None:
            cl.append({"m": [i], "cent": dict(v), "norm": 1.0, "last": arts[i]["pub"], "first": arts[i]["pub"]}); best = len(cl) - 1
        else:
            c = cl[best]; c["m"].append(i)
            for k, w in v.items(): c["cent"][k] = c["cent"].get(k, 0) + w
            c["norm"] = _norm(c["cent"]); c["last"] = max(c["last"], arts[i]["pub"])
        owner[i] = best
        for k, w in v.items(): aidx[k].append((i, w)); cidx[k].add(best)
    # merge pass: fuse clusters that are clearly the same story
    parent = list(range(len(cl)))
    def find(x):
        while parent[x] != x: parent[x] = parent[parent[x]]; x = parent[x]
        return x
    edf = Counter(k for v in vec for k in v if k[0] == "e")
    cand = []
    for a, ca in enumerate(cl):
        dots = defaultdict(float)
        for k, w in ca["cent"].items():
            for b in cidx[k]:
                if b > a: dots[b] += w * cl[b]["cent"][k]
        for b, d in dots.items():
            cb = cl[b]
            if max(ca["last"], cb["last"]) - min(ca["first"], cb["first"]) > window: continue
            s = d / (ca["norm"] * cb["norm"])
            rare = s >= rare_t and any(edf[k] <= 6 for k in ca["cent"] if k[0] == "e" and k in cb["cent"])
            if s >= merge_t or rare: cand.append((s, a, b))
    for s, a, b in sorted(cand, reverse=True):
        ra, rb = find(a), find(b)
        if ra == rb: continue
        ca, cb = cl[ra], cl[rb]
        # Recheck the actual union, not stale pair edges in a transitive chain.
        if not fits(ca, cb): continue
        score = sum(w * cb["cent"].get(k, 0) for k, w in ca["cent"].items()) / (ca["norm"] * cb["norm"])
        rare = score >= rare_t and any(edf[k] <= 6 for k in ca["cent"] if k[0] == "e" and k in cb["cent"])
        if score < merge_t and not rare: continue
        parent[rb] = ra
        ca["m"] = sorted(ca["m"] + cb["m"], key=lambda i: (arts[i]["pub"], arts[i]["title"], arts[i].get("summ", "")))
        for k, w in cb["cent"].items(): ca["cent"][k] = ca["cent"].get(k, 0) + w
        ca["norm"] = _norm(ca["cent"])
        ca["first"], ca["last"] = min(ca["first"], cb["first"]), max(ca["last"], cb["last"])
    groups = defaultdict(list)
    for ci, c in enumerate(cl):
        if find(ci) == ci: groups[ci] = c["m"]
    out = list(groups.values())
    return (out, vec) if with_vectors else out
