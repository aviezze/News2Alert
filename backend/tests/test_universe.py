from news2alert.market.universe import INDICES, instruments, members, tracked, yahoo_symbol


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


def test_tracked_set_is_indices_then_nifty_without_repeats():
    symbols = tracked()
    assert len(symbols) == len(set(symbols)) == 55
    assert symbols[0] == "NIFTY 50"


def test_symbols_are_unique_and_complete():
    rows = instruments()
    assert len({i.symbol for i in rows}) == len(rows)
    assert all(i.name and i.sector and i.yahoo for i in rows)


def test_sensex_has_the_21_december_2026_change():
    sensex = {i.symbol for i in members("SENSEX")}
    assert "SHRIRAMFIN" in sensex
    assert "TRENT" not in sensex
