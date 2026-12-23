"""Fetch a recent US political-news headline corpus on a GitHub Actions runner.

Sources, in order:
  1. GDELT DOC 2.1 API — day-windowed queries over the last N days (primary).
  2. Live RSS snapshot of national political feeds (fallback/supplement).
  3. HuggingFace probe — report-only listing of palewire datasets for future use.

Writes corpus/us/headlines.csv.gz (domain,title,url,seendate,source) and
corpus/us/FETCH_REPORT.md. Designed to run where egress is open; the sandbox
ingests the committed output via git.
"""

import csv
import gzip
import html
import io
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta

OUT_DIR = os.environ.get("OUT_DIR", "corpus/us")
FIELDS = ("domain", "title", "url", "seendate", "source")
DAYS = int(os.environ.get("FETCH_DAYS", "30"))
GDELT_QUERIES = [
    '(sourcecountry:US AND (theme:USPEC_POLITICS_GENERAL1 OR theme:ELECTION))',
    'sourcecountry:US (congress OR senate OR "white house" OR president OR election)',
]
RSS_FEEDS = {
    "politico.com": "https://rss.politico.com/politics-news.xml",
    "thehill.com": "https://thehill.com/feed/",
    "npr.org": "https://feeds.npr.org/1014/rss.xml",
    "foxnews.com": "https://moxie.foxnews.com/google-publisher/politics.xml",
    "cnn.com": "http://rss.cnn.com/rss/cnn_allpolitics.rss",
    "nytimes.com": "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml",
    "washingtonpost.com": "https://feeds.washingtonpost.com/rss/politics",
    "abcnews.go.com": "https://abcnews.go.com/abcnews/politicsheadlines",
    "cbsnews.com": "https://www.cbsnews.com/latest/rss/politics",
    "nbcnews.com": "https://feeds.nbcnews.com/nbcnews/public/politics",
    "axios.com": "https://api.axios.com/feed/politics",
    "newsmax.com": "https://www.newsmax.com/rss/Politics/1/",
    "breitbart.com": "https://www.breitbart.com/politics/feed/",
    "huffpost.com": "https://www.huffpost.com/section/politics/feed",
    "theguardian.com": "https://www.theguardian.com/us-news/us-politics/rss",
    "apnews.com": "https://apnews.com/hub/politics?output=rss",
    "reuters.com": "https://www.reutersagency.com/feed/?best-topics=political-general",
    "usatoday.com": "http://rssfeeds.usatoday.com/UsatodaycomWashington-TopStories",
    "wsj.com": "https://feeds.content.dowjones.io/public/rss/socialpoliticsfeed",
    "msnbc.com": "https://www.msnbc.com/feeds/latest",
    "dailycaller.com": "https://dailycaller.com/section/politics/feed/",
    "motherjones.com": "https://www.motherjones.com/politics/feed/",
    "nationalreview.com": "https://www.nationalreview.com/politics-policy/feed/",
    "salon.com": "https://www.salon.com/category/politics/feed",
    "washingtontimes.com": "https://www.washingtontimes.com/rss/headlines/news/politics/",
}


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "stapled-news-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def clean_title(raw):
    """Feed markup to plain text: decode entities, drop tags, collapse spaces."""
    text = re.sub(r"<[a-zA-Z/!?][^>]*>?", "", html.unescape(raw))
    return re.sub(r"\s+", " ", text).strip()


def fetch_gdelt(days, report):
    rows = {}
    end = datetime.now(UTC)
    for q in GDELT_QUERIES:
        got_q = 0
        for d in range(days):
            day_end = end - timedelta(days=d)
            day_start = day_end - timedelta(days=1)
            params = urllib.parse.urlencode({
                "query": q,
                "mode": "ArtList",
                "format": "json",
                "maxrecords": "250",
                "startdatetime": day_start.strftime("%Y%m%d%H%M%S"),
                "enddatetime": day_end.strftime("%Y%m%d%H%M%S"),
            })
            url = f"https://api.gdeltproject.org/api/v2/doc/doc?{params}"
            data = None
            for attempt in range(4):
                try:
                    data = json.loads(_get(url).decode("utf-8", "replace"))
                    break
                except Exception as e:  # noqa: BLE001
                    if attempt == 3:
                        report.append(f"- GDELT day {d} error: {type(e).__name__}: {e}")
                    time.sleep(10 * (attempt + 1))  # GDELT 429s demand patience
            if data is None:
                continue
            for a in data.get("articles", []):
                u = (a.get("url") or "").split("?")[0]
                t = (a.get("title") or "").strip()
                dom = (a.get("domain") or "").lower()
                dom = dom.removeprefix("www.")
                if u and t and dom and u not in rows:
                    rows[u] = (dom, t, u, a.get("seendate", ""), "gdelt")
                    got_q += 1
            time.sleep(6)  # GDELT enforces ~5s between queries
        report.append(f"- GDELT query `{q[:50]}…`: {got_q} new rows")
    return rows


def fetch_rss(report):
    rows = {}
    title_re = re.compile(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", re.DOTALL)
    link_re = re.compile(r"<link>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</link>", re.DOTALL)
    item_re = re.compile(r"<item>(.*?)</item>", re.DOTALL)
    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for dom, feed in RSS_FEEDS.items():
        try:
            xml = _get(feed).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            report.append(f"- RSS {dom}: FAILED {type(e).__name__}")
            continue
        n = 0
        for item in item_re.findall(xml):
            t = title_re.search(item)
            li = link_re.search(item)
            if not t or not li:
                continue
            title = clean_title(t.group(1))
            url = li.group(1).strip().split("?")[0]
            if title and url and url not in rows:
                rows[url] = (dom, title, url, now, "rss")
                n += 1
        report.append(f"- RSS {dom}: {n} items")
    return rows


GOOGLE_NEWS_FEEDS = [
    # Topic + query feeds; each item carries a <source url=...> publisher tag,
    # so one feed yields many outlets covering the same stories.
    "https://news.google.com/rss/headlines/section/topic/POLITICS?hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=congress&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=white+house&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=senate&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=supreme+court&hl=en-US&gl=US&ceid=US:en",
    "https://news.google.com/rss/search?q=election&hl=en-US&gl=US&ceid=US:en",
]


def fetch_google_news(report):
    rows = {}
    item_re = re.compile(r"<item>(.*?)</item>", re.DOTALL)
    title_re = re.compile(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", re.DOTALL)
    link_re = re.compile(r"<link>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</link>", re.DOTALL)
    source_re = re.compile(r'<source url="([^"]+)"[^>]*>([^<]*)</source>')
    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for feed in GOOGLE_NEWS_FEEDS:
        try:
            xml = _get(feed).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            report.append(f"- GoogleNews {feed[:60]}: FAILED {type(e).__name__}")
            continue
        n = 0
        for item in item_re.findall(xml):
            t = title_re.search(item)
            li = link_re.search(item)
            src = source_re.search(item)
            if not t or not li or not src:
                continue
            # Google News titles end with " - Publisher"; strip that suffix.
            title = clean_title(t.group(1))
            pub = clean_title(src.group(2))
            if title.endswith(" - " + pub):
                title = title[: -(len(pub) + 3)].strip()
            dom = src.group(1).lower()
            dom = re.sub(r"^https?://", "", dom).split("/")[0]
            dom = dom.removeprefix("www.")
            url = li.group(1).strip()
            if title and url and dom and url not in rows:
                rows[url] = (dom, title, url, now, "gnews")
                n += 1
        report.append(f"- GoogleNews {feed[55:90]}: {n} items")
        time.sleep(1)
    return rows


def probe_hf(report):
    try:
        data = json.loads(_get(
            "https://huggingface.co/api/datasets?author=palewire&limit=20"
        ).decode())
        names = [d.get("id") for d in data]
        report.append(f"- HF probe: palewire datasets visible: {names}")
    except Exception as e:  # noqa: BLE001
        report.append(f"- HF probe failed: {type(e).__name__}: {e}")


def load_prior(path):
    """
    Rows of earlier runs, keyed by url. Exits non-zero if the file cannot be read
    in full: main() overwrites it, so a partial read would drop the rest for good.
    """
    rows = {}
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if not set(FIELDS) <= set(reader.fieldnames or ()):
                raise ValueError(f"columns are {reader.fieldnames}")
            for prior in reader:
                rows.setdefault(prior["url"], tuple(prior[k] for k in FIELDS))
    except Exception as e:  # noqa: BLE001
        sys.exit(
            f"error: cannot read the existing corpus {path} "
            f"({type(e).__name__}: {e}); it was left as it is and nothing was fetched"
        )
    return rows


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    store = os.environ.get("CORPUS_STORE", "git")
    if store == "supabase":
        # Supabase holds the corpus: write only this run's rows, no prior merge.
        out = os.path.join(OUT_DIR, "fetch-latest.csv.gz")
        prior_rows = {}
    else:
        out = os.path.join(OUT_DIR, "headlines.csv.gz")
        prior_rows = load_prior(out) if os.path.exists(out) else {}

    report = [f"# US headline fetch — {datetime.now(UTC).isoformat()}", ""]
    mode = os.environ.get("FETCH_MODE", "all")
    rows = {} if mode == "rss" else fetch_gdelt(DAYS, report)
    rss_rows = fetch_rss(report)
    for u, r in rss_rows.items():
        rows.setdefault(u, r)
    gn_rows = fetch_google_news(report)
    for u, r in gn_rows.items():
        rows.setdefault(u, r)
    probe_hf(report)

    # Accumulate across runs: prior corpus rows are kept (URL-keyed). A story
    # still in a feed keeps the date it was first seen, as in the Supabase upsert.
    rows |= prior_rows
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(FIELDS)
    for r in sorted(rows.values()):
        w.writerow(r)
    # Replace in one step: a crash while writing must not leave half a corpus.
    with gzip.open(out + ".tmp", "wt", encoding="utf-8") as f:
        f.write(buf.getvalue())
    os.replace(out + ".tmp", out)

    report.insert(2, f"**Total unique headlines: {len(rows)}**")
    with open(os.path.join(OUT_DIR, "FETCH_REPORT.md"), "w") as f:
        f.write("\n".join(report) + "\n")
    print(f"wrote {len(rows)} rows -> {out}")


if __name__ == "__main__":
    main()
