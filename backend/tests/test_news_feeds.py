from datetime import UTC, datetime, timedelta

import pytest

from news2alert.market.clock import IST
from news2alert.news.feeds import SOURCES, FeedSpec, extra_feeds, parse_feed

NOW = datetime(2026, 12, 21, 14, 0, tzinfo=IST)
NEWS = FeedSpec(name="paper", label="Paper", url="https://paper.test/rss", kind="news", every=45, credibility=0.9)
FILINGS = next(s for s in SOURCES if s.name == "nse")
SEBI = next(s for s in SOURCES if s.name == "sebi")


def rss(*items: str) -> bytes:
    body = "".join(f"<item>{i}</item>" for i in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'.encode()


def test_reads_an_ordinary_item():
    [item] = parse_feed(
        rss(
            "<title>Infosys wins order</title><link>https://paper.test/a</link><guid>a</guid>"
            "<description>Big deal</description><pubDate>Mon, 21 Dec 2026 13:30:00 +0530</pubDate>"
        ),
        NEWS,
        NOW,
    )
    assert (item.title, item.url, item.source, item.kind) == (
        "Infosys wins order",
        "https://paper.test/a",
        "paper",
        "news",
    )
    assert item.published_at == datetime(2026, 12, 21, 13, 30, tzinfo=IST)
    assert (
        item.id == parse_feed(rss("<title>x</title><guid>a</guid><link>https://paper.test/b</link>"), NEWS, NOW)[0].id
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("21-Dec-2026 13:48:37", datetime(2026, 12, 21, 13, 48, 37, tzinfo=IST)),  # NSE
        ("Mon, 21 Dec 2026 09:00:00", datetime(2026, 12, 21, 9, 0, tzinfo=IST)),  # RBI gives no zone
        ("21 Dec, 2026 +0530", datetime(2026, 12, 21, 0, 0, tzinfo=IST)),  # SEBI
        ("Mon, 21 Dec 2026 06:00:00 GMT", datetime(2026, 12, 21, 6, 0, tzinfo=UTC)),
        ("Mon, 21 Dec 2026 18:00:00 +0530", NOW),  # in the future: cannot be newer than now
        ("yesterday-ish", NOW),
        ("", NOW),
    ],
)
def test_dates_in_every_form_the_feeds_use(text, expected):
    [item] = parse_feed(rss(f"<title>t</title><link>https://a.test/1</link><pubDate>{text}</pubDate>"), NEWS, NOW)
    assert item.published_at == expected


def test_old_items_are_dropped():
    old = "<title>t</title><link>https://a.test/1</link><pubDate>Mon, 07 Dec 2026 09:00:00 +0530</pubDate>"
    assert parse_feed(rss(old), NEWS, NOW) == []


def test_hostile_html_becomes_plain_text():
    [item] = parse_feed(
        rss(
            "<title>&lt;b&gt;TCS&lt;/b&gt; &amp;amp; Infosys &lt;script&gt;alert(1)&lt;/script&gt;up"
            "&lt;img src=x onerror=alert(1)&gt;</title><link>https://a.test/1</link>"
        ),
        NEWS,
        NOW,
    )
    assert item.title == "TCS & Infosys up"


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,x", "", "/relative", "https://u:p@a.test/"])
def test_unsafe_links_are_removed_but_the_story_stays(bad):
    [item] = parse_feed(rss(f"<title>t</title><guid>9</guid><link>{bad}</link>"), NEWS, NOW)
    assert item.url is None


def test_items_without_a_title_are_skipped_and_long_titles_cut():
    items = parse_feed(rss("<link>https://a.test/1</link>", f"<title>{'word ' * 200}</title>"), NEWS, NOW)
    assert len(items) == 1
    assert len(items[0].title) <= 300


@pytest.mark.parametrize("junk", [b"", b"<html><body>Access Denied</body></html>", b"\x00\xff\x00", b"{}"])
def test_a_page_that_is_not_a_feed_is_an_error(junk):
    with pytest.raises(ValueError):
        parse_feed(junk, NEWS, NOW)


def test_a_feed_cut_off_halfway_keeps_the_good_part():
    whole = rss("<title>one</title><link>https://a.test/1</link>", "<title>two</title><link>https://a.test/2</link>")
    assert [i.title for i in parse_feed(whole[:-60], NEWS, NOW)][:1] == ["one"]


def test_filings_keep_only_tracked_companies_and_read_well():
    items = parse_feed(
        rss(
            "<title>Infosys Limited</title><link>https://nsearchives.nseindia.in/corporate/INFY_1.pdf</link>"
            "<description>Infosys Limited has informed the Exchange regarding Acquisition of a company</description>"
            "<pubDate>21-Dec-2026 13:00:00</pubDate>",
            "<title>Infosys Limited</title><link>https://nsearchives.nseindia.in/corporate/INFY_1.pdf</link>"
            "<description>Infosys Limited has informed the Exchange regarding Acquisition of a company</description>"
            "<pubDate>21-Dec-2026 13:00:01</pubDate>",
            "<title>ICICI Bank Limited</title><link>https://nsearchives.nseindia.in500004186_1.pdf</link>"
            "<description>Allotment under ESOP |SUBJECT: ESOP</description><pubDate>21-Dec-2026 12:53:00</pubDate>",
            "<title>Ladli Foundation Trust</title><link/><description>Form 1B</description>"
            "<pubDate>21-Dec-2026 12:53:00</pubDate>",
        ),
        FILINGS,
        NOW,
    )
    assert [(i.title, i.symbols) for i in items] == [
        ("Infosys: Acquisition of a company", ("INFY",)),
        ("ICICI Bank: Allotment under ESOP", ("ICICIBANK",)),
    ]
    assert items[0].url and items[1].url is None  # the exchange published a broken link


def test_sebi_keeps_policy_and_drops_recovery_notices():
    items = parse_feed(
        rss(
            "<title>Recovery Certificate No. 8484</title>"
            "<link>https://www.sebi.gov.in/enforcement/recovery-proceedings/x.html</link>",
            "<title>Review of F&amp;O rules</title><link>https://www.sebi.gov.in/legal/circulars/dec-2026/y.html</link>",
        ),
        SEBI,
        NOW,
    )
    assert [i.title for i in items] == ["Review of F&O rules"]


def test_no_default_feed_needs_permission_it_does_not_have():
    assert not any("google" in s.url or "moneycontrol" in s.url for s in SOURCES)
    assert all(s.url.startswith("https://") for s in SOURCES)


def test_the_owner_can_add_feeds():
    [feed] = extra_feeds("My Paper|https://my.paper/rss")
    assert (feed.label, feed.url, feed.kind) == ("My Paper", "https://my.paper/rss", "news")
    assert extra_feeds("") == []
    with pytest.raises(ValueError):
        extra_feeds("no address")
    with pytest.raises(ValueError):
        extra_feeds("Local|file:///etc/passwd")


def test_items_are_fresh_only_for_a_week():
    at = NOW - timedelta(days=6)
    item = f"<title>t</title><pubDate>{at:%a, %d %b %Y %H:%M:%S} +0530</pubDate>"
    assert len(parse_feed(rss(item), NEWS, NOW)) == 1
