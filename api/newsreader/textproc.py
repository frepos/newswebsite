"""Tokenizing and feature extraction. No external dependencies."""
import math, re
from collections import Counter
from decimal import Decimal

STOP = set("""a an the of to in on for and or but is are was were be been with as at by from that this it its his her their
after before over into out up down new says said say will has have had not no more than also amid about against who what when
how why which us we our you your they them off can could may would year years day days one two first last live news here
there while still just like get gets got make makes made take takes being during under between through across around""".split())
CAPSTOP = set("""the this that these there what when where who why how after before while with from into over also but and for latest
watch video photos opinion analysis monday tuesday wednesday thursday friday saturday sunday january february march april may june
july august september october november december here his her their its says said new live explained what""".split())

DEMONYMS = {"ukrainian": "ukraine", "russian": "russia", "israeli": "israel", "chinese": "china", "iranian": "iran", "french": "france",
            "german": "germany", "british": "britain", "indian": "india", "japanese": "japan", "american": "us", "brazilian": "brazil",
            "spanish": "spain", "palestinian": "palestine", "syrian": "syria", "turkish": "turkey", "pakistani": "pakistan",
            "venezuelan": "venezuela", "congolese": "congo", "sudanese": "sudan", "afghan": "afghanistan", "korean": "korea", "taiwanese": "taiwan"}

def _clean(s): return re.sub(r"[’‘]s\b|'s\b", "", s.replace("’", "'"))

def stem(w):
    w = DEMONYMS.get(w, w)
    if w in DEMONYMS.values(): return w
    if len(w) > 4 and w.endswith("ies"): return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us")): return w[:-1]
    return w

def words(s): return [stem(w) for w in re.findall(r"[a-z][a-z'-]{2,}", _clean(s).lower()) if w not in STOP]

def entities(s):
    """Capitalized words (and the lowercase forms of names) as a crude entity set."""
    return [stem(w.lower()) for w in re.findall(r"\b[A-Z][a-z]{2,}\b", _clean(s)) if w.lower() not in CAPSTOP and w.lower() not in STOP]


def amounts(s):
    """Comparable explicit amounts/rates, not bare dates or counts (6.3bn == 6.3 billion)."""
    units = {"billion": "b", "bn": "b", "b": "b", "million": "m", "mn": "m", "m": "m",
             "trillion": "t", "thousand": "k", "k": "k", "percent": "%", "%": "%"}
    result = []
    pattern = r"(?<![\w.])([$€£])?(\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(billion\b|million\b|trillion\b|thousand\b|percent\b|bn\b|mn\b|[bmk]\b|%))?"
    for match in re.finditer(pattern, s, re.IGNORECASE):
        currency, number, unit = match.groups()
        if currency or unit:
            number = format(Decimal(number.replace(",", "")).normalize(), "f")
            result.append((currency or "") + number + units.get((unit or "").lower(), ""))
    return result

def jaccard(a, b): return len(a & b) / (len(a | b) or 1)

def vectorize(arts, ent_weight=1.5, title_weight=3):
    """Unit TF-IDF vectors: w: words, e: crude names, n: explicit amounts/rates."""
    N, df, raw = len(arts), Counter(), []
    for a in arts:
        c = Counter()
        for t in words(a["title"]): c["w:" + t] += title_weight
        for t in words(a.get("summ", "")): c["w:" + t] += 1
        for t in amounts(a["title"]): c["n:" + t] += title_weight
        for t in amounts(a.get("summ", "")): c["n:" + t] += 1
        for t in entities(a["title"] + " . " + a.get("summ", "")): c["e:" + t] += 1
        for t in entities(a["title"]): c["e:" + t] += title_weight
        raw.append(c); df.update(c.keys())
    out = []
    for c in raw:
        v = {k: (1 + math.log(n)) * math.log((N + 1) / (df[k] + .5)) * (ent_weight if k[0] == "e" else 1) for k, n in c.items()}
        nr = math.sqrt(sum(x * x for x in v.values())) or 1
        out.append({k: x / nr for k, x in v.items()})
    return out

def norm_name(s): return re.sub(r"[^a-z0-9]", "", s.lower().replace(".com", "").removeprefix("the "))
