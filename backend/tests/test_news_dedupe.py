import pytest

from news2alert.news.dedupe import same_story


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Infosys wins $500 million deal from European bank", "Infosys wins $500 million deal from a European bank"),
        ("Sensex falls 450 points, Nifty below 25,600", "Nifty below 25,600; Sensex falls 450 points"),
        ("RBI holds repo rate at 5.25%", "RBI holds repo rate at 5.25% | Business Standard"),
    ],
)
def test_the_same_story_in_other_words(a, b):
    assert same_story(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("TCS Q3 profit up 5%", "TCS Q3 profit up 8%"),
        ("TCS shares rise after Q3 results", "TCS shares fall after Q3 results"),
        ("HDFC Bank opens 100 branches", "ICICI Bank opens 100 branches"),
        ("Karnataka Bank opens 100 branches", "Saraswat Bank opens 100 branches"),
        ("Reliance shares hit a one-year high", "Reliance Power shares hit a one-year high"),
        ("Stock market today", "Gold price today"),
        ("Sensex ends higher", "Sensex ends lower"),
    ],
)
def test_different_stories_stay_apart(a, b):
    assert not same_story(a, b)
