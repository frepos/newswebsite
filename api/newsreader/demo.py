"""Developer seed: realistic fictional stories so the UI can be developed offline. `python -m newsreader.demo`. Never run in production."""
import random, time, hashlib
from . import catalogue, db, config

TOPICS = [  # (headline variants, snippet, category hint)
 ("Iran and IAEA agree on new inspection schedule after Tehran talks", "Officials said inspectors would return to key sites within weeks as both sides described the talks as constructive.", "Politics"),
 ("Oil edges higher as Hormuz shipping concerns return", "Crude futures rose after insurers raised premiums for tankers transiting the Strait of Hormuz.", "Energy"),
 ("Tehran stocks rally as rial steadies after central bank move", "The benchmark index gained for a third session while the currency recovered from last week's low.", "Markets"),
 ("Iranian president to visit Gulf capitals in regional tour", "The trip comes as diplomats discuss de-escalation and trade corridors across the Persian Gulf.", "Politics"),
 ("Fed holds rates, signals cuts could come in early spring", "Policymakers pointed to cooling inflation but cautioned that the labour market remains resilient.", "Economy"),
 ("Chipmaker unveils new AI accelerator as demand surges", "The company said data-centre orders have doubled, lifting its shares in after-hours trading.", "Tech"),
 ("Storm batters coast, thousands evacuated ahead of landfall", "Forecasters warned of dangerous surge and flooding as the system moved ashore overnight.", "Climate & Science"),
 ("Ceasefire talks resume as aid convoys wait at the border", "Mediators said a framework could be agreed within days, though key disputes remain unresolved.", "Conflict"),
 ("Champions League draw sets up heavyweight last-16 ties", "Several former winners were paired in a draw that organisers called the most balanced in years.", "Sports"),
 ("WHO warns of rising respiratory infections across winter", "Health officials urged vaccination and said hospitals in several regions were already under pressure.", "Health"),
 ("Iran's non-oil exports climb as new trade routes open", "Customs data showed a double-digit rise, driven by petrochemicals and agricultural goods.", "Economy"),
 ("Summit ends with pledge on tariffs and supply chains", "Leaders agreed to a joint statement but stopped short of binding commitments on trade barriers.", "Politics"),
]
OUTLETS = ["BBC News", "Reuters", "Bloomberg", "The Guardian", "CNBC", "Associated Press", "Financial Times", "Al Jazeera", "CNN", "The Economist", "DW", "NPR", "Fox Business", "Nikkei Asia", "Forbes"]

def seed(path=None, seed_=7):
    rnd, now = random.Random(seed_), time.time()
    con = db.connect(path); catalogue.sync_outlets(con); items = []
    for ti, (title, snip, desk) in enumerate(TOPICS):
        for k in range(rnd.randint(2, 6)):
            o = rnd.choice(OUTLETS); age = rnd.uniform(0.2, 40) * 3600 + ti * 1800
            variant = title if k == 0 else title.replace("agree", "reach deal").replace("rally", "climb").replace("Tehran", "Tehran").split(" as ")[0] + (" - analysis" if k % 3 == 2 else "")
            u = "https://example.com/" + hashlib.sha1(f"{o}{ti}{k}".encode()).hexdigest()[:10]
            img = f"https://picsum.photos/seed/{ti}{k}/640/360" if k % 2 == 0 else None
            items.append(dict(url=u, outlet=o, title=variant if k else title, snippet=snip, pub=int(now - age), image=img, hint=desk))
    n = catalogue.ingest(con, items, now); catalogue.publish(con, now)
    catalogue.save_trends(con, {"hormuz": ("Strait of Hormuz", 50000, "US"), "iaea": ("IAEA talks", 20000, "GB"), "fed": ("Fed rates", 200000, "US")}, now)
    con.close(); return n

if __name__ == "__main__":
    print("seeded", seed(), "articles")
