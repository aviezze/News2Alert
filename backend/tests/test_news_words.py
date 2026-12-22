import pytest

from news2alert.news.models import Tone
from news2alert.news.words import promo, slang, words_only


@pytest.mark.parametrize(
    "text",
    [
        "RELIANCE locked in upper circuit",
        "aaj tezi hai bazaar mein",
        "Suzlon to the moon 🚀🚀",
        "ye stock udega",
        "multibagger pick",
        "mandi nahi aayegi, tezi aayegi",
    ],
)
def test_bullish_slang(text):
    assert slang(text) > 0


@pytest.mark.parametrize(
    "text",
    [
        "three days of lower circuit",
        "bhaari giravat",
        "portfolio doob gaya",
        "sab bech do bhai",
        "📉📉",
        "mandi aa gayi",
    ],
)
def test_bearish_slang(text):
    assert slang(text) < 0


@pytest.mark.parametrize(
    "text", ["Infosys results tomorrow", "not a multibagger", "tezi nahi dikh rahi", "short circuit"]
)
def test_no_slang(text):
    assert slang(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "Sure shot call for tomorrow, 100% profit",
        "Target ₹500 guaranteed, buy now",
        "Join our Telegram for free tips",
        "Operator stock, big move coming",
        "jackpot call today dm me",
    ],
)
def test_promotional_language_is_flagged_with_a_reason(text):
    assert promo(text)


@pytest.mark.parametrize(
    "text",
    [
        "Infosys target price raised to ₹1,900 by Jefferies",
        "SEBI warns against guaranteed return schemes",
        "Beware of sure shot tips on Telegram, it is a scam",
        "Holding TCS for the long term",
        "Telecom operator Airtel adds users",
    ],
)
def test_ordinary_talk_is_not_flagged(text):
    assert promo(text) == ()


@pytest.mark.parametrize("text", ["Sure shot call", "Operator stock", "join telegram"])
def test_flags_never_accuse(text):
    assert not any(word in reason.lower() for reason in promo(text) for word in ("fraud", "scam", "fake", "illegal"))


@pytest.mark.parametrize(
    ("text", "tone"),
    [
        ("Infosys profit rises 12%, beats estimates", Tone.BULLISH),
        ("HDFC Bank shares tumble as margins shrink", Tone.BEARISH),
        ("Board meeting on 14 January", Tone.NEUTRAL),
        ("Losses narrow at Eternal", Tone.BULLISH),
    ],
)
def test_word_list_works_with_no_model_at_all(text, tone):
    result = words_only(text)
    assert result.tone is tone
    assert result.model == "words"
    assert result.bullish + result.bearish + result.neutral == pytest.approx(1)
