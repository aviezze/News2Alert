from datetime import timedelta

import pytest
from conftest import OPEN_AT, make_news

from news2alert.radar.news import causes, important, read_news

NOW = OPEN_AT + timedelta(hours=3)
CLOSE = OPEN_AT - timedelta(hours=18)


def item(id, title="Infosys update", minutes=10, **kw):
    return make_news(id, title=title, published_at=NOW - timedelta(minutes=minutes), symbols=("INFY",), **kw)


@pytest.mark.parametrize(
    ("title", "direction"),
    [
        ("SEBI order bars broker linked to Infosys", -1),
        ("CBI raids Infosys offices in fraud probe", -1),
        ("Infosys CEO resigns", -1),
        ("Jefferies downgrades Infosys", -1),
        ("Infosys Q3 profit misses estimates", -1),
        ("India's HCLTech shares slump after Q3 revenue miss", -1),
        ("HCLTech net profit falls 8% in Q3", -1),
        ("USFDA issues warning letter to Cipla plant", -1),
        ("Promoter offloads 2% in block deal", 0),
        ("Infosys Q3 profit beats estimates", 1),
        ("CLSA upgrades Infosys to buy", 1),
        ("Infosys raises revenue guidance", 1),
    ],
)
def test_headlines_that_move_shares(title, direction):
    found = important(title)
    assert found is not None
    assert found.direction == direction


@pytest.mark.parametrize(
    "title",
    [
        "HCL Technologies: Trading Window closure pursuant to SEBI (Prohibition of Insider Trading) Regulations",
        "Infosys to hold board meeting",
        "Infosys opens a new office in Pune",
        "Infosys allots shares under ESOP",
        "Infosys schedules analyst meet",
    ],
)
def test_routine_headlines_are_not_important(title):
    assert important(title) is None


def test_an_important_headline_is_quoted_once():
    signals = read_news(
        [item("a", "Infosys CEO resigns"), item("b", "Infosys CEO resigns, shares fall")], NOW, CLOSE, []
    )
    [signal] = [s for s in signals if s.kind == "headline"]
    assert "Infosys CEO resigns" in signal.text
    assert signal.points <= 15


def test_more_news_than_usual_for_the_hour():
    many = [item(str(i), f"Infosys story {i}") for i in range(6)]
    quiet_week = [1, 0, 1, 0, 1]
    assert "stories" in {s.kind for s in read_news(many, NOW, CLOSE, quiet_week)}
    busy_week = [6, 5, 7, 6, 6]
    assert "stories" not in {s.kind for s in read_news(many, NOW, CLOSE, busy_week)}


def test_too_little_past_means_no_comparison():
    many = [item(str(i), f"Infosys story {i}") for i in range(6)]
    assert "stories" not in {s.kind for s in read_news(many, NOW, CLOSE, [0, 0])}


def test_a_swing_in_tone():
    before = [item(f"o{i}", f"Infosys wins deal {i}", minutes=300 + i, score=0.8) for i in range(3)]
    after = [item(f"n{i}", f"Infosys loses client {i}", minutes=5 + i, score=-0.8) for i in range(3)]
    [swing] = [s for s in read_news(before + after, NOW, CLOSE, []) if s.kind == "tone"]
    assert "worse" in swing.text
    assert "tone" not in {s.kind for s in read_news(before + after[:1], NOW, CLOSE, [])}


def test_promotional_and_future_items_are_ignored():
    promo = item("p", "Infosys fraud exposed, join telegram", kind="social", promo=("Asks you to join a group",))
    later = item("f", "Infosys CEO resigns", minutes=-30)
    assert read_news([promo, later], NOW, CLOSE, []) == []
    assert causes([promo, later], NOW, CLOSE) == []


def test_causes_put_the_telling_headline_first_and_skip_old_news():
    items = [
        item("plain", "Infosys to open campus", minutes=5),
        item("key", "Infosys misses estimates", minutes=200, score=-0.9),
        item("old", "Infosys CEO resigns", minutes=60 * 24 * 3),
    ]
    assert [n.id for n in causes(items, NOW, CLOSE)] == ["key", "plain"]
