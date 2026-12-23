"""scripts/fetch_us_news.py with every network call replaced."""

import csv
import gzip
import importlib.util
import pathlib

import pytest

HEADER = "domain,title,url,seendate,source\n"
PRIOR = HEADER + "".join(
    f"a.com,Story {i},http://a.com/{i},20260101T000000Z,rss\n" for i in range(300)
)
FEED = """<rss><item><title><![CDATA[Fresh story]]></title><link>http://p.com/new?utm=1</link></item>
<item><title>Story 7</title><link>http://a.com/7</link></item></rss>"""


@pytest.fixture
def fetch(tmp_path, monkeypatch):
    """The script, writing to tmp_path, with one working feed and no other network."""
    monkeypatch.delenv("CORPUS_STORE", raising=False)
    monkeypatch.setenv("FETCH_MODE", "rss")
    spec = importlib.util.spec_from_file_location(
        "fetch_us_news", pathlib.Path(__file__).parents[2] / "scripts" / "fetch_us_news.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def get(url, timeout=30):
        if url == mod.RSS_FEEDS["politico.com"]:
            return FEED.encode()
        raise TimeoutError

    monkeypatch.setattr(mod, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(mod, "_get", get)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    return mod


def _rows(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        return {r["url"]: r for r in csv.DictReader(f)}


def test_new_rows_are_added_to_the_prior_corpus(fetch, tmp_path):
    out = tmp_path / "headlines.csv.gz"
    # A repeated url in the file is harmless and must not stop the daily run.
    out.write_bytes(gzip.compress((PRIOR + PRIOR[len(HEADER):]).encode()))
    fetch.main()

    rows = _rows(out)
    assert len(rows) == 301
    assert rows["http://p.com/new"]["title"] == "Fresh story"
    assert "Total unique headlines: 301" in (tmp_path / "FETCH_REPORT.md").read_text()


def test_first_run_creates_the_corpus(fetch, tmp_path):
    fetch.main()
    assert set(_rows(tmp_path / "headlines.csv.gz")) == {"http://p.com/new", "http://a.com/7"}


@pytest.mark.parametrize(
    "damaged",
    [
        gzip.compress(PRIOR.encode())[:-200],  # interrupted write or download
        b"",
        b"<<<<<<< HEAD\n",
        gzip.compress(PRIOR.replace("url", "link", 1).encode()),
    ],
    ids=["truncated", "empty", "not-gzip", "wrong-columns"],
)
def test_unreadable_prior_corpus_is_never_replaced(fetch, tmp_path, damaged):
    """The run used to go on with the rows it could read, overwrite and exit 0."""
    out = tmp_path / "headlines.csv.gz"
    out.write_bytes(damaged)
    with pytest.raises(SystemExit) as stop:
        fetch.main()

    assert stop.value.code not in (0, None)  # the workflow then skips its commit step
    assert "headlines.csv.gz" in str(stop.value.code)
    assert out.read_bytes() == damaged


def test_failed_write_keeps_the_prior_corpus(fetch, tmp_path, monkeypatch):
    out = tmp_path / "headlines.csv.gz"
    out.write_bytes(gzip.compress(PRIOR.encode()))
    before = out.read_bytes()
    real_open = gzip.open

    def full_disk(path, mode="rb", *args, **kwargs):
        f = real_open(path, mode, *args, **kwargs)
        if "w" in mode:
            f.write("domain,ti")
            f.close()
            raise OSError("No space left on device")
        return f

    monkeypatch.setattr(fetch.gzip, "open", full_disk)
    with pytest.raises(OSError, match="No space"):
        fetch.main()
    assert out.read_bytes() == before


def test_supabase_mode_ignores_and_keeps_the_local_corpus(fetch, tmp_path, monkeypatch):
    """The table holds the corpus: write this run's rows only, whatever lies around."""
    monkeypatch.setenv("CORPUS_STORE", "supabase")
    out = tmp_path / "headlines.csv.gz"
    out.write_bytes(b"damaged")
    fetch.main()
    assert out.read_bytes() == b"damaged"
    assert set(_rows(tmp_path / "fetch-latest.csv.gz")) == {"http://p.com/new", "http://a.com/7"}


def test_story_seen_again_keeps_its_first_date(fetch, tmp_path):
    """seendate becomes published_at. The Supabase upsert keeps the first row too."""
    out = tmp_path / "headlines.csv.gz"
    out.write_bytes(gzip.compress(PRIOR.encode()))
    fetch.main()
    assert _rows(out)["http://a.com/7"]["seendate"] == "20260101T000000Z"


def test_titles_are_stored_as_text_not_html(fetch, tmp_path, monkeypatch):
    feed = (
        "<rss><item><title>Trump&#8217;s &lt;em&gt;big&lt;/em&gt; plan: R&amp;D &#038; more"
        '</title><link>http://p.com/1</link><source url="https://www.p.com">P &amp; Co</source>'
        "</item></rss>"
    )
    suffixed = feed.replace("</title>", " - P &amp; Co</title>").replace("p.com/1", "p.com/2")
    monkeypatch.setattr(
        fetch, "_get",
        lambda url, timeout=30: (suffixed if "news.google.com" in url else feed).encode(),
    )
    fetch.main()
    rows = _rows(tmp_path / "headlines.csv.gz")
    assert {r["title"] for r in rows.values()} == {"Trump\u2019s big plan: R&D & more"}
    assert {r["source"] for r in rows.values()} == {"rss", "gnews"}
