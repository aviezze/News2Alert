from datetime import datetime, timedelta

import pytest
from conftest import make_news

from news2alert.market.clock import IST
from news2alert.news.tone import summarise

NOW = datetime(2026, 12, 21, 14, 0, tzinfo=IST)


def news(n, score, hours=1, **kw):
    return make_news(f"id{n}", published_at=NOW - timedelta(hours=hours), score=score, symbols=("TCS",), **kw)


def test_too_little_news_gives_no_verdict():
    result = summarise([news(1, 0.9), news(2, 0.9)], NOW)
    assert result.score is None
    assert result.items == 2


def test_counts_and_average():
    items = [news(1, 0.8, tone="BULLISH"), news(2, 0.8, tone="BULLISH"), news(3, -0.8, tone="BEARISH"), news(4, 0.0)]
    result = summarise(items, NOW)
    assert (result.bullish, result.bearish, result.neutral) == (2, 1, 1)
    assert result.score == pytest.approx(0.2)


def test_new_items_count_more_than_old_ones():
    assert summarise([news(1, 0.8, hours=1), news(2, 0.8, hours=1), news(3, -0.8, hours=40)], NOW).score > 0.6


def test_promotional_posts_are_left_out_of_the_score():
    items = [news(i, 0.9, kind="social", promo=("Promises a sure profit",)) for i in range(9)]
    result = summarise(items, NOW)
    assert result.score is None
    assert result.promotional == 9


def test_a_story_about_many_companies_counts_less_for_each():
    shared = [make_news("a", published_at=NOW, score=-0.9, symbols=("TCS", "INFY", "HCLTECH", "TECHM"))]
    assert summarise([news(1, 0.3, hours=0), news(2, 0.3, hours=0), *shared], NOW).score > 0
