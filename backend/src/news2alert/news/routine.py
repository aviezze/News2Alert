"""Exchange filings that say nothing new: paperwork that companies must send in. They are hidden, never deleted.

NSE puts a subject on every filing, from a fixed list, and the app keeps it in the headline. Fixed rules on that are easy
to explain. A language model often takes "closure of the trading window" or "loss of certificates" for bad news.
"""

import re
from functools import lru_cache

KINDS = [
    (name, re.compile(pattern, re.IGNORECASE))
    for name, pattern in (
        ("Trading window", r"\btrading (?:window|plan)\b"),
        ("Share certificates", r"\b(?:loss|lost|duplicate|misplaced)\b.{0,30}\bcertificates?\b"),
        ("Newspaper copy", r"\bnewspaper\b"),
        ("Employee shares", r"\b(?:esops?|esos|esps|rsus?)\b|\bemployees?['’]? stock\b|\bstock options?\b"),
        (
            "Investor meeting",
            r"\banalysts?\s*/|\b(?:analyst|investor)s?['’]? (?:meet|meeting|call|day|presentation)\b|\bcon\. ?call\b"
            r"|\bearnings call\b|\btranscripts?\b|\b(?:audio|video) recording",
        ),
        (
            "Bond paperwork",
            r"\bpayment of interest\b|\bconfirmation of redemption\b|\bno dues certificate\b|\bcommercial papers?\b"
            r"|\bregulation (?:50 ?\(1\)|57)|\brecord date updates\b|\bcorporate bonds/debentures\b",
        ),
        (
            "Certificates and forms",
            r"\bregulation (?:74 ?\(5\)|7 ?\(3\)|40 ?\((?:9|10)\)|13 ?\(3\)|27 ?\(2\)|31 ?\(1\))|\binvestor complaints?\b"
            r"|\bshareholding pattern\b|\bcorporate governance report\b|\bsecretarial compliance\b"
            r"|\bstatement of deviation|\breconciliation of share capital\b",
        ),
        (
            "Company details",
            r"\bchange (?:in|of) (?:the )?registered office\b|\baddress change\b|\bunclaimed (?:dividends?|shares)\b|\biepf\b"
            r"|\bregistrar (?:and|&) (?:share )?transfer agents?\b",
        ),
        (
            "Shareholder meeting",
            r"\bpostal ballot\b|\bshareholders'? meetings?\b|\bscrutini[sz]er|\bvoting results?\b|\be-?voting\b"
            r"|\b(?:notice|proceedings) of\b.{0,40}\b(?:agm|egm|general meeting)\b|\bbook closure\b|\bannual report\b"
            r"|\bbusiness responsibility\b|\bbrsr\b",
        ),
        # The exchange asks for the same filing once more in a form that computers read. The one for people came before.
        ("Copy for computers", r"\bxbrl\b"),
    )
]
DECIDED = re.compile(r"\boutcome of (?:the )?(?:board|committee)", re.IGNORECASE)
ASKED = re.compile(
    r"\bmerger|\bamalgamat|\bdemerger|\bbuy-?back|\bbonus\b|\bsplit\b|\bsub-?division|\bdelist", re.IGNORECASE
)


@lru_cache(maxsize=10_000)
def routine(title: str) -> str:
    """What kind of paperwork a filing is, or "" when it may say something new."""
    if DECIDED.search(title):
        return ""
    name = next((name for name, pattern in KINDS if pattern.search(title)), "")
    return "" if name == "Shareholder meeting" and ASKED.search(title) else name
