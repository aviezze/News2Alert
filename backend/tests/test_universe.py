from news2alert.market.universe import INDICES, instruments, look_up, members, priced, tracked, yahoo_symbol


def test_index_membership_counts():
    assert len(members("NIFTY50")) == 50
    assert len(members("BANKNIFTY")) == 14
    assert len(members("SENSEX")) == 30


def test_changes_made_in_2025_and_2026_are_in():
    nifty = {i.symbol for i in members("NIFTY50")}
    assert {"BSE", "TMPV", "ETERNAL", "MAXHEALTH", "INDIGO"} <= nifty
    assert not {"TATAMOTORS", "WIPRO", "INDUSINDBK", "ZOMATO"} & nifty


def test_yahoo_symbols():
    assert yahoo_symbol("RELIANCE") == "RELIANCE.NS"
    assert yahoo_symbol("M&M") == "M&M.NS"
    assert yahoo_symbol("BAJAJ-AUTO") == "BAJAJ-AUTO.NS"
    assert yahoo_symbol("NIFTY 50") == "^NSEI"
    assert yahoo_symbol("SENSEX") == "^BSESN"


def test_home_page_indices():
    assert [i.symbol for i in INDICES] == ["NIFTY 50", "SENSEX", "BANK NIFTY", "NIFTY IT", "INDIA VIX"]


def test_news_is_followed_for_200_shares_and_prices_for_50():
    assert len(members("NEXT50")) == 50 and len(members("MIDCAP100")) == 100
    assert len(tracked()) == len(set(tracked())) == 205
    assert len(priced()) == len(set(priced())) == 55
    assert tracked()[:55] == priced() and tracked()[0] == "NIFTY 50"


def test_people_find_a_share_by_what_they_type():
    typed = {"dmart": "DMART", "Paytm": "PAYTM", "vedanta": "VEDL", "wipro": "WIPRO", "Nykaa": "NYKAA",
             "siemens": "SIEMENS",
             "bank of india": "BANKINDIA", "zomato": "ETERNAL", "lic": "LICI", "hal": "HAL",
             "policybazaar": "POLICYBZR"}  # fmt: skip
    assert {w: getattr(look_up(w), "symbol", None) for w in typed} == typed
    assert look_up("adani") is None and look_up("tata") is None  # several fit


def test_symbols_are_unique_and_complete():
    rows = instruments()
    assert len({i.symbol for i in rows}) == len(rows)
    assert all(i.name and i.sector and i.yahoo for i in rows)


def test_sensex_has_the_21_december_2026_change():
    sensex = {i.symbol for i in members("SENSEX")}
    assert "SHRIRAMFIN" in sensex
    assert "TRENT" not in sensex
