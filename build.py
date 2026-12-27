"""Builds index.html from public RSS feeds. Python 3.9+, no dependencies."""
import json, os, random, re, html, pathlib, datetime as dt, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).parent
NOW = dt.datetime.now(dt.timezone.utc)
def gn(site): return f"https://news.google.com/rss/search?q=site:{site}+when:1d&hl=en-GB&gl=GB&ceid=GB:en"
# name, url, default topic, paywalled
NEWS = [
 ("Reuters", gn("reuters.com"), "World", 1), ("Associated Press", gn("apnews.com"), "World", 0),
 ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml", "World", 0),
 ("BBC", "https://feeds.bbci.co.uk/sport/rss.xml", "Sports", 0),
 ("The Guardian", "https://www.theguardian.com/world/rss", "World", 0),
 ("The Guardian", "https://www.theguardian.com/environment/rss", "Environment", 0),
 ("The Guardian", "https://www.theguardian.com/culture/rss", "Culture", 0),
 ("The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "World", 1),
 ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "World", 0),
 ("Financial Times", "https://www.ft.com/world?format=rss", "Economics & Finance", 1),
 ("The Economist", "https://www.economist.com/finance-and-economics/rss.xml", "Economics & Finance", 1),
 ("Bloomberg", "https://feeds.bloomberg.com/politics/news.rss", "Politics", 1),
 ("Bloomberg", "https://feeds.bloomberg.com/technology/news.rss", "Technology & AI", 1),
 ("Politico", "https://www.politico.eu/feed/", "Politics", 0),
 ("Nature", "https://www.nature.com/nature.rss", "Science", 1),
 ("BBC", "https://feeds.bbci.co.uk/news/business/rss.xml", "Business", 0),
]
LONG = [
 ("Foreign Affairs", "https://www.foreignaffairs.com/rss.xml", "Analysis", 1),
 ("The Atlantic", "https://www.theatlantic.com/feed/all/", "Long read", 1),
 ("The Guardian Long Read", "https://www.theguardian.com/news/series/the-long-read/rss", "Long read", 0),
 ("Our World in Data", "https://ourworldindata.org/atom.xml", "Analysis", 0),
 ("The Daily, NYT", "https://feeds.simplecast.com/54nAGcIl", "Podcast", 0),
 ("The Ezra Klein Show", "https://feeds.simplecast.com/82FI35Px", "Podcast", 0),
 ("Today in Focus", "https://www.theguardian.com/news/series/todayinfocus/podcast.xml", "Podcast", 0),
 ("Throughline, NPR", "https://feeds.npr.org/510333/podcast.xml", "Podcast", 0),
]
YOUTUBE = ["@kidologyco", "@PredictiveHistory", "@bigthink", "@greatartexplained", "@Nerdwriter1", "@ThenNow",
           "@PhilosophyTube", "@TheSchoolofLifeTV", "@FDSignifire", "@TaylorLorenz", "@PursuitofWonder",
           "@dwdocumentary", "@frontline", "@Vox", "@TLDRnews", "@CaspianReport", "@johnnyharris"]
for n, u in [("Aeon", "https://aeon.co/feed.rss"), ("Psyche", "https://psyche.co/feed"),
             ("The Marginalian", "https://www.themarginalian.org/feed/"), ("JSTOR Daily", "https://daily.jstor.org/feed/"),
             ("Open Culture", "https://www.openculture.com/feed"), ("London Review of Books", "https://www.lrb.co.uk/feeds/rss"),
             ("Jacobin", "https://jacobin.com/feed/"), ("The New Yorker", "https://www.newyorker.com/feed/culture"),
             ("Vogue", "https://www.vogue.com/feed/rss"),
             ("Mini Philosophy newsletter", "https://miniphilosophy.substack.com/feed")]:
    LONG.append((n, u, "Long read", int(n in ("London Review of Books", "The New Yorker", "Vogue"))))

# Used only if a free YouTube API key is stored as the YT_KEY secret
SEARCHES = ["life changing video essay", "philosophy video essay", "how to read a painting", "James Baldwin speech",
    "Angela Davis speech", "great political speech", "history video essay", "psychology of attention lecture",
    "economics video essay", "how to argue well", "culture criticism video essay", "surprising science documentary"]

def discover():
    key, found = os.environ.get("YT_KEY"), []
    if not key: return found
    for q in random.Random(NOW.toordinal()).sample(SEARCHES, 2):  # 2 searches per run stays within the free quota
        try:
            api = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode(dict(
                part="snippet", type="video", q=q, maxResults=12, videoDuration="medium", relevanceLanguage="en", safeSearch="moderate", key=key))
            for r in json.loads(get(api))["items"]:
                s, v = r["snippet"], r["id"]["videoId"]
                found.append(dict(title=html.unescape(s["title"]), url=f"https://www.youtube.com/watch?v={v}", source=s["channelTitle"],
                    date=s["publishedAt"].replace("Z", "+00:00"), image=f"https://i.ytimg.com/vi/{v}/hqdefault.jpg", desc=s.get("description", "")[:220],
                    topic="Discovery", pay=0, kind="Video", mins=""))
        except Exception as ex: print("YouTube search failed:", type(ex).__name__)
    return found

# Found by name in Apple's public podcast directory
PODCASTS = ["The Rest Is History", "Within Reason", "The Rest Is Science", "The Rest Is Politics",
    "Pretty Lonesome", "Stuff You Should Know", "Planet Money", "Hidden Brain", "In Our Time", "You're Dead to Me",
    "How To The Atlantic", "Anything Goes Emma Chamberlain", "Philosophize This", "Freakonomics Radio", "Speaking of Psychology"]
TOPICS = {
 "Geopolitics": r"war|nato|ceasefire|sanctions|missile|diploma|troops|summit|treaty",
 "Politics": r"election|parliament|president|minister|senate|congress|vote",
 "Technology & AI": r"\bai\b|artificial intelligence|chip|software|cyber",
 "Economics & Finance": r"inflation|econom|central bank|interest rate|tariff|markets",
 "Environment": r"climate|emissions|wildfire|flood|biodiversity",
 "History & Society": r"history|century|society|migration|protest",
}

REGIONS = {"Asia": "asia", "Europe": "europe", "Middle East": "middle_east", "Africa": "africa",
           "Latin America": "latin_america", "US & Canada": "us_and_canada"}
GUARDIAN = {"Asia": "world/asia-pacific", "Europe": "world/europe-news", "Middle East": "world/middleeast",
            "Africa": "world/africa", "Latin America": "world/americas", "US & Canada": "us-news"}
for region, slug in REGIONS.items():
    NEWS.append(("BBC", f"https://feeds.bbci.co.uk/news/world/{slug}/rss.xml", "World|" + region, 0))
    NEWS.append(("The Guardian", f"https://www.theguardian.com/{GUARDIAN[region]}/rss", "World|" + region, 0))

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal RSS reader)"})
    return urllib.request.urlopen(req, timeout=20).read()

def clean(s): return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())
def tag(e): return e.tag.split("}")[-1]

def date(s):
    try: d = parsedate_to_datetime(s)
    except Exception:
        try: d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception: return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)

def parse(xml, source, topic, pay):
    out = []
    for e in ET.fromstring(xml).iter():
        if tag(e) not in ("item", "entry"): continue
        f, link, img, mins, audio = {}, "", "", "", ""
        for c in e.iter():
            t = tag(c)
            if t == "enclosure" and c.get("type", "").startswith("audio"): audio = c.get("url", "")
            if t == "link":
                if c.get("rel", "alternate") == "alternate": link = link or c.get("href") or (c.text or "").strip()
                if c.get("rel") == "enclosure" and c.get("type", "").startswith("image"): img = c.get("href")
            elif t in ("thumbnail", "content", "enclosure") and c.get("url"):
                if t == "thumbnail" or "image" in c.get("type", c.get("medium", "")) or re.search(r"\.(jpe?g|png|webp)|guim\.co", c.get("url")): img = c.get("url")
            elif t == "duration" and c.text:
                p = [float(x) for x in c.text.split(":") if x.replace(".", "").isdigit()]
                secs = sum(x * 60 ** i for i, x in enumerate(reversed(p)))
                mins = f"{round(secs/60)} min" if secs else ""
            elif c.text and t not in f: f[t] = c.text
        d = date(f.get("pubDate") or f.get("published") or f.get("updated") or f.get("date") or "")
        title = clean(f.get("title"))
        link = link or f.get("guid", "")
        if not link.startswith("http"): link = audio
        if not (d and title and link.startswith("http")) or d > NOW + dt.timedelta(hours=1): continue  # never guess
        google = "news.google.com" in link
        if google: title = title.rsplit(" - ", 1)[0]
        desc = "" if google else clean(f.get("description") or f.get("summary"))
        opinion = re.search(r"/(opinion|commentisfree|commentary)/", link) or title.startswith(("Opinion", "Analysis"))
        for name, rx in TOPICS.items():
            if topic in ("World", "Politics") and re.search(rf"\b({rx})", title, re.I): topic_ = name; break
        else: topic_ = topic
        out.append(dict(title=title, url=link, source=source, date=d.isoformat(), image=img, desc=desc[:220],
                        topic=topic_, pay=pay, kind="Opinion or analysis" if opinion else "News", mins=mins))
    return out

def feed(f):
    name, url, topic, pay = f
    topic, _, region = topic.partition("|")
    try: return name, [dict(i, region=region) for i in parse(get(url), name, topic, pay)[:40]]
    except Exception as ex:
        print("unavailable:", name, ex); return name, []

def mix(items):
    """The newest episode plus five picked from the back catalogue, changing daily."""
    items = sorted(items, key=lambda i: i["date"], reverse=True)
    older = items[1:]
    return items[:1] + random.Random(NOW.toordinal()).sample(older, min(5, len(older)))

def podcast(name):
    try:
        key = lambda s: re.sub(r"[^a-z]", "", s.lower())
        term = urllib.parse.urlencode(dict(media="podcast", term=name, limit=10))
        for r in json.loads(get("https://itunes.apple.com/search?" + term))["results"]:
            title, who = key(r.get("collectionName", "")), key(r.get("artistName", ""))
            if name == "How To The Atlantic": ok = title.startswith("howto") and "atlantic" in who
            elif name == "Anything Goes Emma Chamberlain": ok = title.startswith("anythinggoes") and "chamberlain" in title + who
            else: ok = title.startswith(key(name))
            if ok and r.get("feedUrl"):
                return name, mix(parse(get(r["feedUrl"]), r["collectionName"], "Podcast", 0))
        print("not found:", name)
    except Exception as ex:
        print("unavailable:", name, ex)
    return name, []

def youtube(handle):
    try:
        cid = re.search(r'"externalId":"(UC[\w-]{22})"', get(f"https://www.youtube.com/{handle}").decode()).group(1)
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
        xml = get(url)
        channel = ET.fromstring(xml).findtext("{http://www.w3.org/2005/Atom}title") or handle[1:]
        items = mix(parse(xml, channel, "Video", 0))
        for i in items:
            v = urllib.parse.parse_qs(urllib.parse.urlparse(i["url"]).query).get("v")
            if v: i["image"] = f"https://i.ytimg.com/vi/{v[0]}/hqdefault.jpg"
        return handle, items
    except Exception as ex:
        print("unavailable:", handle, ex); return handle, []

def rank(items):
    """Importance = how many different outlets carry a similar headline, then recency."""
    words = [set(re.findall(r"[a-z]{4,}", i["title"].lower())) for i in items]
    for i, a in zip(items, words):
        i["score"] = len({j["source"] for j, b in zip(items, words) if len(a & b) >= 3} | {i["source"]})
    return sorted(items, key=lambda i: (i["score"], i["date"]), reverse=True)

def pictures():
    """Decorative pictures come only from your pictures folder."""
    return [dict(src="pictures/" + urllib.parse.quote(p.name), credit="", url="")
            for p in sorted((ROOT / "pictures").glob("*")) if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]

def timeline():
    """Human-edited Wikipedia year page; January 1-7 still shows the previous year."""
    year = (NOW - dt.timedelta(days=7)).year
    try:
        api = f"https://en.wikipedia.org/w/api.php?action=query&format=json&prop=extracts&explaintext=1&titles={year}"
        text = next(iter(json.loads(get(api))["query"]["pages"].values()))["extract"]
        body = re.split(r"\n== Events ==", text)[1]
        body = re.split(r"\n== [^=]", body)[0]
        lines = [l.strip() for l in body.splitlines() if re.match(r"(January|February|March|April|May|June|July|August|September|October|November|December) \d", l)]
        return dict(year=year, events=lines)
    except Exception as ex:
        print("timeline unavailable:", ex); return dict(year=year, events=[])

def main():
    with ThreadPoolExecutor(8) as pool:
        news = list(pool.map(feed, NEWS)); longs = list(pool.map(feed, LONG)); vids = list(pool.map(youtube, YOUTUBE)); pods = list(pool.map(podcast, PODCASTS))
    fresh = [i for _, x in news for i in x]
    store = ROOT / "archive.json"
    old = json.loads(store.read_text()) if store.exists() else []
    merged = {}
    for i in old + fresh:  # the same article in two feeds keeps its region
        merged[i["url"]] = dict(i, region=i.get("region") or merged.get(i["url"], {}).get("region", ""))
    everything = list(merged.values())
    recent = [i for i in everything if date(i["date"]) > NOW - dt.timedelta(days=2)]
    ranked = {i["url"]: i for i in rank(recent)}
    # keep all of the last 45 days, then only stories carried by 3+ outlets, for up to 400 days
    keep = [i for i in everything if (NOW - date(i["date"])).days < 45 or (i.get("score", 1) >= 3 and (NOW - date(i["date"])).days < 400)]
    store.write_text(json.dumps(keep))
    data = dict(built=NOW.isoformat(), news=sorted(keep, key=lambda i: i["date"], reverse=True),
                long=sorted([i for _, x in longs for i in x[:5]] + [i for _, x in vids + pods for i in x] + discover(), key=lambda i: i["date"], reverse=True),
                pics=pictures(), timeline=timeline(),
                down=[f"{n}" for n, x in news + longs + vids + pods if not x])
    blob = json.dumps(data).replace("<", "\\u003c")
    (ROOT / "index.html").write_text((ROOT / "template.html").read_text().replace("__DATA__", blob), encoding="utf-8")
    print(len(fresh), "stories fetched;", len(data["down"]), "feeds unavailable")

if __name__ == "__main__": main()
