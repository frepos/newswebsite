"""Desk tagging by keyword rules. Primary desk needs a clear signal; a secondary must be nearly as strong."""
import re
from collections import Counter

DESKS = {
 "Politics": r"elect|vote|parliament|president|minister|senate|congress|government|party|campaign|coalition|opposition|treaty|summit|sanction|diplomat",
 "Conflict": r"wars?\b|strike|attack|military|ceasefire|evacuat|humanitarian|occupied|frontline|truce|troops|missile|drone|killed|hostage|army|bomb|rebel|invasion|shelling|airstrike",
 "Markets": r"stocks?|shares|equit|bonds?|yields?|treasur|currenc|forex|dollar|euro\b|yen|index|dow\b|nasdaq|s&p|ftse|nikkei|bitcoin|crypto|commodit|gold\b|rally|selloff|sell-off|wall street|investors?",
 "Economy": r"econom|inflation|gdp|recession|central bank|fed\b|federal reserve|ecb|interest rate|rate cut|rate hike|jobs|unemployment|tariff|trade|budget|fiscal|stimulus|debt|deficit|imf|world bank",
 "Companies": r"earnings|profits?|revenue|merger|acquisition|acquire|takeover|ipo\b|bankrupt|layoffs?|ceo\b|shareholder|dividend|startup|quarterly|compan|firm\b|stake|buyout",
 "Energy": r"oil|crude|opec|natural gas|lng\b|energy|pipeline|refiner|renewable|solar|wind power|nuclear|electricity|power grid|fuel|petrol|barrel",
 "Tech": r"tech|ai\b|artificial|software|cyber|chip|data|app\b|robot|startup|google|apple|microsoft|meta\b|openai|space|satellite",
 "Climate & Science": r"climate|storm|earthquake|flood|wildfire|hurricane|typhoon|emission|heat|drought|species|nasa|scien|volcano|cyclone",
 "Health": r"health|disease|virus|outbreak|vaccine|hospital|cancer|epidemic|drug|medic",
 "Crime & Justice": r"court|trial|police|arrest|murder|convict|sentenc|prosecut|jail|prison|verdict|judge|charged|appeal|lawsuit|fraud|smuggl",
 "Sports": r"match|league|cup|goal|player|coach|olympic|tennis|football|cricket|champion|tournament|f1|formula|fifa|nba|nfl",
}
RX = {k: re.compile(r"\b(?:%s)" % v) for k, v in DESKS.items()}
ALL = list(DESKS)

def classify(text, hints=()):
    ds = Counter({k: len(r.findall(text.lower())) for k, r in RX.items()})
    for h in hints:
        if h in ds: ds[h] += 3
    top = ds.most_common(2)
    ds_ = [k for k, v in top[:1] if v >= 3] + [k for k, v in top[1:] if v >= max(4, .6 * top[0][1])]
    return ds_ or ["General"]

EVERGREEN = re.compile(r"\b(how to|tips?|best \d+|top \d+|deals?|sale|coupons?|review|turn your|rising home equity|you need to know)\b", re.I)
