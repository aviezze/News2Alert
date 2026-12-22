import csv
from importlib.resources import files
from pathlib import Path

import pytest

from news2alert.market.universe import members, tracked
from news2alert.news.link import company, link


@pytest.mark.parametrize(
    ("headline", "expected"),
    [
        ("RIL Q3 profit rises 9% on retail strength", {"RELIANCE"}),
        ("Reliance shares hit record high", {"RELIANCE"}),
        ("Reliance Power surges 10% after debt deal", set()),
        ("Reliance Infra wins arbitration", set()),
        ("India cuts reliance on Russian oil", set()),
        ("India's Reliance on Imported Oil Grows", set()),
        ("Jio adds 3 million users in November", {"RELIANCE"}),
        ("Jio Financial Services gets SEBI nod", {"JIOFIN"}),
        ("HDFC Bank's margin may shrink", {"HDFCBANK"}),
        ("HDFC AMC profit up 20%", {"HDFCAMC"}),
        ("HDFC Life premium growth slows", {"HDFCLIFE"}),
        ("HDFC Securities picks five stocks for 2027", set()),
        ("SBI raises lending rates", {"SBIN"}),
        ("SBI Life Insurance new business premium up", {"SBILIFE"}),
        ("SBI Cards tumbles on asset quality worries", {"SBICARD"}),
        ("Kotak Institutional Equities downgrades ITC", {"ITC"}),
        ("ITC Hotels slips below issue price", set()),
        ("Kotak Mahindra Bank names new CEO", {"KOTAKBANK"}),
        ("Tech Mahindra bags order, Mahindra & Mahindra sales up", {"TECHM", "M&M"}),
        ("M&M SUV bookings cross one lakh", {"M&M"}),
        ("M&M Financial Services raises funds", {"M&MFIN"}),
        ("L&T wins large order", {"LT"}),
        ("L&T Finance profit up, L&T Technology Services down", {"LTF"}),
        ("Titan Q3 update: jewellery sales jump", {"TITAN"}),
        ("Tech titan Google opens Hyderabad office", set()),
        ("Tech Titan Google opens Hyderabad office", set()),
        ("BEL gets Rs 1,200 crore defence order", {"BEL"}),
        ("BSE Sensex falls 500 points", set()),
        ("BSE Ltd shares rally on F&O volumes", {"BSE"}),
        ("Zomato parent Eternal gains as Blinkit grows", {"ETERNAL"}),
        ("IndiGo cancels 40 flights amid fog", {"INDIGO"}),
        ("Indigo Paints reports weak quarter", set()),
        ("Tata Motors commercial vehicle sales up 12%", {"TMCV"}),
        ("Tata Motors Passenger Vehicles hit by JLR shutdown", {"TMPV"}),
        ("Dr. Reddy’s gets USFDA approval", {"DRREDDY"}),
        ("Infosys, TCS, HCLTech gain as rupee weakens", {"INFY", "TCS", "HCLTECH"}),
        ("New TCS rules on foreign remittance", set()),
        ("Bajaj Housing Finance slips; Bajaj Finance steady", {"BAJFINANCE"}),
        ("Trent Boult takes five wickets", set()),
        (
            "Tata Motors launches a new electric car",
            set(),
        ),  # the car maker or the truck maker? The headline does not say
        ("India's crude oil imports rise as Russian oil gets cheaper", set()),
        ("Indian oil refiners look to the Gulf", set()),
        ("Oil India finds gas in Andaman", {"OIL"}),
        ("Indian Oil to raise Rs 5,000 crore, HPCL and BPCL cut prices", {"IOC", "HINDPETRO", "BPCL"}),
        ("An Indian bank and two brokers fined", set()),
        ("Indian Bank cuts MCLR by 5 bps", {"INDIANB"}),
        ("Reserve Bank of India fines Bank of India and Union Bank of India", {"BANKINDIA", "UNIONBANK"}),
        ("City Union Bank to open 75 branches", set()),
        ("Indian hotels expect a record New Year", set()),
        ("Indian Hotels signs 20 new Taj properties", {"INDHOTEL"}),
        ("LIC raises stake in SBI; LIC Housing Finance profit up", {"LICI", "SBIN", "LICHSGFIN"}),
        ("Gold futures rise on MCX as dollar weakens", set()),
        ("MCX shares jump 6% on record volumes", {"MCX"}),
        ("Motilal Oswal upgrades Persistent Systems to buy", {"PERSISTENT"}),
        ("Persistent rain delays Prestige's new project", set()),
        ("Siemens Energy order book swells, Siemens steady", {"ENRIN", "SIEMENS"}),
        ("Vedanta Aluminium lists; Vedanta falls 3%", {"VAML", "VEDL"}),
        ("PNB Housing Finance rises, PNB flat", {"PNB"}),
        ("Adani Power, Adani Green and Adani Total Gas rally", {"ADANIPOWER", "ADANIGREEN", "ATGL"}),
        ("Paytm, Policybazaar and Nykaa gain on Q3 hopes", {"PAYTM", "POLICYBZR", "NYKAA"}),
        ("ICICI Lombard and ICICI Prudential Life report premiums", {"ICICIGI"}),
        ("What a great idea for your portfolio", set()),
        ("Buy $TATASTEEL and #HDFCBANK", {"TATASTEEL", "HDFCBANK"}),
        ("", set()),
    ],
)
def test_headlines_reach_the_right_company(headline, expected):
    assert set(link(headline).symbols) == expected


@pytest.mark.parametrize(
    ("text", "market"),
    [
        ("Sensex, Nifty end lower as FIIs sell", True),
        ("RBI keeps repo rate unchanged", True),
        ("Rupee falls to record low against dollar", True),
        ("Infosys wins order", False),
        ("Bakery chain opens tenth store", False),
    ],
)
def test_market_wide_news_is_marked(text, market):
    assert link(text).market is market


def test_social_posts_need_market_words_for_everyday_names():
    assert link("Titan is my favourite moon", social=True).symbols == ()
    assert link("Titan share price target 4200", social=True).symbols == ("TITAN",)
    assert link("Nifty little trick for cleaning pans", social=True).market is False
    assert link("Nifty support at 25500, sell on rise", social=True).market is True
    assert link("BankNifty looks weak", social=True).market is True


@pytest.mark.parametrize(
    ("name", "symbol"),
    [
        ("Reliance Industries Limited", "RELIANCE"),
        ("HDFC Bank Limited", "HDFCBANK"),
        ("Larsen & Toubro Limited", "LT"),
        ("Dr. Reddy's Laboratories Limited", "DRREDDY"),
        ("BSE Limited", "BSE"),
        ("Jio Credit Limited", None),
        ("Kotak Mahindra Investments Limited", None),
        ("Mahindra & Mahindra Financial Services Limited", "M&MFIN"),
        ("Bajaj Housing Finance Limited", None),
        ("City Union Bank Limited", None),
        ("Oil and Natural Gas Corporation Limited", "ONGC"),
        ("B&B Triplewall Containers Limited", None),
    ],
)
def test_filings_match_on_the_whole_company_name(name, symbol):
    assert company(name) == symbol


OFFICIAL = [line.split("|") for line in (Path(__file__).parent / "official_names.txt").read_text().splitlines()]


@pytest.mark.parametrize(("symbol", "name"), OFFICIAL)
def test_the_exchanges_own_names_of_the_next_50_and_the_midcap_100(symbol, name):
    """From NSE Indices' lists of 22 December 2026. A filing often writes Limited instead of Ltd."""
    assert company(name) == company(name.replace("Ltd.", "Limited")) == symbol
    assert link(f"{name} reports results").symbols == (symbol,)


def test_the_lists_are_complete():
    assert {s for s, _ in OFFICIAL} == {i.symbol for g in ("NEXT50", "MIDCAP100") for i in members(g)}


def test_every_equity_has_its_exchange_name():
    rows = csv.DictReader(files("news2alert.news").joinpath("aliases.csv").read_text("utf-8").splitlines())
    named = {r["symbol"] for r in rows}
    assert {s for s in tracked() if " " not in s and s != "SENSEX"} <= named
