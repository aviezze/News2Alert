from datetime import datetime, timedelta

import pytest

from news2alert.market.clock import IST
from news2alert.news.bluesky import parse_posts, searches

NOW = datetime(2026, 12, 21, 14, 0, tzinfo=IST)


def post(text, minutes=5, labels=(), author_labels=(), **extra):
    at = (NOW - timedelta(minutes=minutes)).isoformat()
    return {
        "uri": f"at://did:plc:abc123/app.bsky.feed.post/{abs(hash(text)) % 9999}",
        "author": {
            "did": "did:plc:abc123",
            "handle": "trader.bsky.social",
            "labels": [{"val": v} for v in author_labels],
        },
        "record": {"text": text, "createdAt": at},
        "labels": [{"val": v} for v in labels],
        "likeCount": 3,
        "repostCount": 1,
        "replyCount": 0,
        "quoteCount": 0,
    } | extra


def test_reads_a_post():
    [item] = parse_posts({"posts": [post("Nifty support at 25500")]}, NOW)
    assert item.kind == "social"
    assert item.title == "Nifty support at 25500"
    assert item.author == "@trader.bsky.social"
    assert item.reach == 4
    assert item.url.startswith("https://bsky.app/profile/trader.bsky.social/post/")
    assert item.published_at == NOW - timedelta(minutes=5)


def test_respects_people_who_hide_from_logged_out_viewers_and_labelled_posts():
    posts = [
        post("Nifty buy", author_labels=["!no-unauthenticated"]),
        post("Nifty sell", labels=["porn"]),
        post("Sensex up"),
    ]
    assert [i.title for i in parse_posts({"posts": posts}, NOW)] == ["Sensex up"]


def test_off_topic_and_old_posts_are_dropped():
    posts = [post("What a nifty little trick"), post("Sensex up", minutes=60 * 30)]
    assert parse_posts({"posts": posts}, NOW) == []


def test_a_post_with_missing_parts_does_not_stop_the_rest():
    broken = [{"uri": "x"}, post("Nifty 50 closes higher", record={"text": None}), post("Sensex up")]
    assert [i.title for i in parse_posts({"posts": broken}, NOW)] == ["Sensex up"]


@pytest.mark.parametrize("answer", [{}, {"posts": None}, []])
def test_an_unexpected_answer_is_an_error(answer):
    with pytest.raises(ValueError):
        parse_posts(answer, NOW)


def test_searches_return_to_the_market_often_and_reach_every_company():
    order = searches()
    first = [next(order) for _ in range(300)]
    assert first.count("nifty") >= 20
    assert "Infosys" in first and "Wipro" in first
    assert "State Bank of India" in first


def test_the_age_of_the_account_is_kept_when_known():
    young = post("Sensex up")
    young["author"]["createdAt"] = (NOW - timedelta(days=3)).isoformat()
    assert [i.author_days for i in parse_posts({"posts": [young, post("Nifty 50 down")]}, NOW)] == [3, None]
