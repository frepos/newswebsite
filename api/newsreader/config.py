"""Settings: the source/lens registry (YAML) plus a few environment overrides."""
import os, pathlib, re, yaml

HERE = pathlib.Path(__file__).resolve().parent
REG_FILE = pathlib.Path(os.environ.get("NEWSREADER_SOURCES_FILE", HERE / "config" / "news.yaml"))
with REG_FILE.open(encoding="utf-8") as f:
    REG = yaml.safe_load(f)

DB_PATH = str(pathlib.Path(os.getenv("NEWSREADER_DATA") or HERE.parents[1] / "data") / "newsreader" / "reports.sqlite")
TIERS = REG["tiers"]
ALIASES = REG.get("aliases", {})
KNOWN_TIER = {s["name"]: s["tier"] for s in REG["sources"] if s["kind"] != "gnews"} | REG.get("known_outlets", {})
MY_SOURCES = REG["my_sources"]
SOURCES = REG["sources"]
TREND_MARKETS = REG.get("trend_markets", ["US"])
SCHEDULE = REG.get("schedule", {})
WINDOW_H = max(48, int(os.environ.get("NEWSREADER_COLLECTION_HOURS", SCHEDULE.get("window_hours", 72))))
OFFLINE = os.environ.get("NEWSREADER_OFFLINE", "0") == "1"
HTTP_TIMEOUT = int(os.environ.get("NEWSREADER_HTTP_TIMEOUT", "12"))
WORKERS = max(1, min(8, int(os.environ.get("NEWSREADER_WORKERS", "4"))))
ARCHIVE_LIMIT = max(0, int(os.environ.get("NEWSREADER_ARCHIVE_MAX_BYTES", str(2 * 1024**3))))
ARCHIVE_IMAGE_LIMIT = 2 * 1024**2

_terms = REG.get("lens", {}).get("terms", ["Iran"])
LENS_RX = re.compile(r"\b(?:%s)\b" % "|".join(re.escape(t) for t in _terms), re.I)

# Product categories (chips on the World tab) from the desk classifier's labels.
CATEGORIES = ["top", "world", "politics", "conflict", "business", "tech", "science", "health", "sports"]
DESK_TO_CAT = {
    "Politics": "politics", "Conflict": "conflict", "Markets": "business", "Economy": "business",
    "Companies": "business", "Energy": "business", "Tech": "tech", "Climate & Science": "science",
    "Health": "health", "Sports": "sports", "Crime & Justice": "world", "General": "world",
}

SCHEDULE = {**SCHEDULE, "enabled": os.getenv("NEWSREADER_SCHEDULE_ENABLED", "1") == "1", "every_seconds": max(60, int(os.getenv("NEWSREADER_REFRESH_SECONDS", "60")))}
ENRICHMENT_WORKERS = max(1, min(4, int(os.getenv("NEWSREADER_ENRICHMENT_WORKERS", "2"))))
MAX_REPORTS_PER_SOURCE = max(1, min(1000, int(os.getenv("NEWSREADER_MAX_REPORTS_PER_SOURCE", "200"))))
