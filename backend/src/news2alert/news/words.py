"""Market slang (English, Hindi, Hinglish), promotional phrases, and a plain word list for when no model is ready."""

import re

from .models import Sentiment, Tone

SLANG = {
    "upper circuit": 1.0, "tezi": 0.8, "multibagger": 0.7, "rocket": 0.6, "to the moon": 0.8, "breakout": 0.5,
    "udega": 0.8, "udd raha": 0.8, "ud raha": 0.8, "bhaag raha": 0.8, "bhagega": 0.8, "khareed lo": 0.7, "kharid lo": 0.7,
    "le lo": 0.4, "paisa double": 0.8, "lambi race ka ghoda": 0.9, "all time high": 0.6, "buy on dips": 0.5,
    "short covering": 0.5, "maal": 0.0,
    "lower circuit": -1.0, "mandi": -0.8, "giravat": -0.8, "girawat": -0.8, "girega": -0.8, "gir gaya": -0.8,
    "gir raha": -0.8, "gira diya": -0.7, "doob gaya": -1.0, "doob gaye": -1.0, "dooba": -0.8, "barbaad": -0.9,
    "barbad": -0.9, "bech do": -0.7, "becho": -0.6, "nuksaan": -0.7, "nuksan": -0.7, "phat gaya": -0.7,
    "sell on rise": -0.6, "bull trap": -0.7, "dead cat bounce": -0.7, "khoon kharaba": -0.9, "bloodbath": -0.9,
}  # fmt: skip
EMOJI = {"🚀": 0.6, "📈": 0.6, "🐂": 0.6, "💎": 0.3, "📉": -0.7, "🐻": -0.6, "🩸": -0.7}
NOT_BEFORE = {"not", "no", "never", "without", "isnt", "aint", "dont", "nahi", "nahin", "koi"}
NOT_AFTER = {"nahi", "nahin", "mat"}

PROMO = (
    (r"\bsure ?shot\b|guarante+d|\b100 ?% (?:profit|return|sure|accurate)|risk[- ]free profit|pakka profit",
     "Promises a sure profit"),
    (r"\boperators?[- ](?:stocks?|calls?|based|driven|game|entry)|\boperator (?:active|aa gaya|loaded)", "Mentions “operators”"),
    (r"\bjoin (?:my|our|us|the|this)?\s*(?:free |premium |paid |vip )?(?:on )?(?:telegram|whats ?app|channel|group)"
     r"|\bt\.me/|\bwa\.me/|\bdm (?:me|for)\b|premium group", "Asks you to join a group or message someone"),
    (r"\b(?:free|paid|insider|hot|jackpot|btst|intraday) (?:tips?|calls?|news)\b|\bjackpot (?:stock|share)", "Offers a tip"),
    (r"\bbefore it'?s too late|\blast chance|\bdon'?t miss|\bjaldi (?:karo|lo|khareed)", "Pushes you to act fast"),
)  # fmt: skip
WARNING = re.compile(r"\b(?:beware|scam|fraud|fake|warn(?:s|ing|ed)?|avoid|sebi (?:bars|bans|fines|cracks))\b", re.I)

GOOD = """rise rises rising rose gain gains gained up higher jump jumps jumped surge surges surged rally rallies rallied climb
climbs beat beats strong stronger growth grow grows record profit upgrade upgrades upgraded raises raised wins win won bags
approval approved expands bullish soars soar boost boosts improves improved outperform recovery recovers rebound dividend
buyback order orders""".split()
BAD = """fall falls falling fell drop drops dropped down lower slip slips slipped slump slumps sink sinks tumble tumbles tumbled
miss misses missed weak weaker loss losses decline declines declined downgrade downgrades downgraded cut cuts shrink shrinks
penalty fine fined probe fraud default defaults bearish crash crashes plunge plunges plunged resigns resignation recall ban
layoffs worries worry selloff strike halts halted""".split()
TURNED = re.compile(
    r"\b(?:loss|losses|decline|npa|npas|bad loans?|debt|deficit) (?:narrows?|narrowed|shrinks?|falls?|eases?|declines?)"
    r"|\b(?:losses|loss) (?:narrow|shrink|cut)", re.I)  # fmt: skip


def _hits(text: str) -> list[float]:
    low = re.sub(r"['’]", "", text.lower())
    # Clause by clause, so that "no fall, only rise" does not cancel the rise.
    found = [hit for clause in re.split(r"[.,;:!?|\n]+", low) for hit in _clause(re.findall(r"[a-z]+", clause))]
    return found + [weight for sign, weight in EMOJI.items() if sign in text]


def _clause(words: list[str]) -> list[float]:
    found, i = [], 0
    while i < len(words):
        for size in (4, 3, 2, 1):
            phrase = " ".join(words[i : i + size])
            if i + size <= len(words) and SLANG.get(phrase):
                before, after = set(words[max(0, i - 3) : i]), set(words[i + size : i + size + 2])
                if not (before & NOT_BEFORE or after & NOT_AFTER):
                    found.append(SLANG[phrase])
                i += size - 1
                break
        i += 1
    return found


def slang(text: str) -> float | None:
    """From -1 (bearish) to 1 (bullish), or None when there is no slang."""
    hits = _hits(text)
    total = sum(hits)
    return max(-1.0, min(1.0, total)) if hits and total else None


def promo(text: str) -> tuple[str, ...]:
    if WARNING.search(text):
        return ()
    return tuple(reason for pattern, reason in PROMO if re.search(pattern, text, re.IGNORECASE))


def make(bullish: float, bearish: float, neutral: float, model: str, reasons: tuple[str, ...] = ()) -> Sentiment:
    total = bullish + bearish + neutral
    bullish, bearish, neutral = bullish / total, bearish / total, neutral / total
    top = max(bullish, bearish, neutral)
    tone = Tone.NEUTRAL if neutral == top or bullish == bearish else Tone.BULLISH if bullish == top else Tone.BEARISH
    return Sentiment(tone=tone, bullish=bullish, bearish=bearish, neutral=neutral, model=model, promo=reasons)


def words_only(text: str) -> Sentiment:
    turned = len(TURNED.findall(text))
    words = re.findall(r"[a-z]+", TURNED.sub(" ", text).lower())
    good, bad = sum(w in GOOD for w in words) + turned, sum(w in BAD for w in words)
    if good == bad:
        return make(0.1, 0.1, 0.8, "words")
    lean = min(0.45 + 0.1 * abs(good - bad), 0.7)
    rest = 1 - lean
    side = (lean, 0.25 * rest) if good > bad else (0.25 * rest, lean)
    return make(*side, 0.75 * rest, "words")
