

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
