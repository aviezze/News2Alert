from datetime import timedelta

import pytest
from conftest import OPEN_AT, make_news

from news2alert.radar.activity import look
from news2alert.radar.price import Reading, Signal

NOW = OPEN_AT + timedelta(hours=3)
CALM = Reading()
SPIKE = Reading(60, 1, 8.0, (Signal("day", 45, "Up 8%"), Signal("volume", 15, "Heavy")))


def post(n, text="Holding TCS for long term", author=None, days=900, promo=(), minutes=30):
    return make_news(
        f"p{n}", kind="social", source="bluesky", title=text, author=author or f"@u{n}", author_days=days,
        promo=promo, published_at=NOW - timedelta(minutes=minutes),
    )  # fmt: skip


def test_nothing_unusual():
    result = look([post(1), post(2, "TCS results next week")], CALM, NOW, None)
    assert result.score < 10
    assert result.reasons == ()


def test_the_same_text_from_many_accounts():
    posts = [post(i, f"TCS will fly tomorrow, load up now {'!' * (i % 3)}") for i in range(8)]
    result = look(posts, CALM, NOW, None)
    assert result.score >= 25
    assert any("8 accounts posted nearly the same text" in r for r in result.reasons)


def test_one_person_repeating_themselves_is_not_many_accounts():
    posts = [post(i, "TCS will fly tomorrow, load up now", author="@same") for i in range(8)]
    assert look(posts, CALM, NOW, None).score < 10


def test_new_accounts_and_promotional_wording():
    posts = [
        post(i, f"TCS idea number {i} for {'abcdefgh'[i]} people", days=4, promo=("Offers a tip",)) for i in range(6)
    ]
    result = look(posts, CALM, NOW, None)
    text = " ".join(result.reasons)
    assert "less than a month old" in text
    assert "promotional" in text
    assert result.score >= 35


def test_a_spike_nobody_can_explain():
    assert any("no company news" in r.lower() for r in look([], SPIKE, NOW, None).reasons)
    explained = [make_news("n", published_at=NOW - timedelta(hours=2), title="TCS wins big order")]
    assert look(explained, SPIKE, NOW, None).score < look([], SPIKE, NOW, None).score


def test_the_pattern_models_count_only_when_extreme():
    assert look([], CALM, NOW, 0.9).score == 0
    assert 0 < look([], CALM, NOW, 0.999).score <= 20


def test_everything_together_stays_within_100_and_never_accuses():
    posts = [post(i, "TCS sure shot rocket", days=2, promo=("Promises a sure profit",)) for i in range(30)]
    result = look(posts, SPIKE, NOW, 1.0)
    assert 80 <= result.score <= 100
    for word in ("fraud", "scam", "manipulat", "illegal", "pump"):
        assert word not in " ".join(result.reasons).lower()


def test_old_posts_do_not_count():
    posts = [post(i, "TCS will fly tomorrow", minutes=60 * 30) for i in range(8)]
    assert look(posts, CALM, NOW, None).score == 0


@pytest.mark.parametrize("days", [None])
def test_unknown_account_age_is_not_treated_as_new(days):
    posts = [post(i, f"TCS thought {i} {'xyzabcde'[i]}", days=days) for i in range(8)]
    assert not any("month old" in r for r in look(posts, CALM, NOW, None).reasons)
