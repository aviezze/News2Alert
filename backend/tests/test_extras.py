import smtplib
from datetime import date, timedelta

import pytest
from conftest import OPEN_AT
from test_api import running

from news2alert.desk.mail import Mail
from news2alert.models import Bar, Quality, Update
from news2alert.news.flows import parse_flow

# The layout of NSDL's page, with its real figures for 21 December 2026.
PAGE = """<table><tr><th colspan='9'>Daily Trends in FPI Investments on 21-Dec-2026</th></tr>
<tr><th>Reporting <br/>Date</th><th>Debt/Equity</th><th>Conversion <br/>(1 USD TO INR)*</th></tr>
<tr><td rowspan='25'>21-Dec-2026</td><td rowspan='3'>Equity</td><td>Stock Exchange</td><td align='right'>37231.54</td>
<td>30192.33</td><td>7039.21</td><td>762.10</td><td rowspan='25'> Rs.92.3659</td></tr>
<tr><td>Primary market & others</td><td>3387.46</td><td>0.00</td><td>3387.46</td><td>366.74</td></tr>
<tr><td>Sub-total</td><td>40619.00</td><td>30192.33</td><td>10426.67</td><td>1128.84</td></tr>
<tr><td>Debt-General Limit</td><td>Stock Exchange</td><td>182.68</td><td>288.48</td><td>(105.80)</td></tr></table>"""


def test_foreign_investors_net_buying_and_selling():
    flow = parse_flow(PAGE)
    assert (flow.day, flow.bought, flow.sold, flow.net) == (date(2026, 12, 21), 40619.00, 30192.33, 10426.67)
    selling = PAGE.replace(
        "<td>40619.00</td><td>30192.33</td><td>10426.67", "<td>100.00</td><td>350.50</td><td>(250.50)"
    )
    assert parse_flow(selling).net == -250.5


def test_a_changed_page_gives_no_number():
    for wrong in ("<p>Down for maintenance</p>", PAGE.replace("Sub-total", "Sum"), PAGE.replace("10426.67", "99.00")):
        with pytest.raises(ValueError):
            parse_flow(wrong)


async def test_flows_and_candles(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        assert (await system.http.get("/api/flows")).json() is None
        await system.bus.set_flow(parse_flow(PAGE))
        assert (await system.http.get("/api/flows")).json()["net"] == 10426.67
        start = OPEN_AT.replace(hour=0, minute=0)
        bars = [
            Bar(symbol="TCS", interval="1d", ts=start - timedelta(days=9 - i), open=10 + i, high=13 + i, low=9 + i,
                close=12 + i, volume=1, source="t", quality=Quality.DELAYED)
            for i in range(9)
        ]  # fmt: skip
        await system.storage.write(Update(bars=bars))
        found = (await system.http.get("/api/candles?symbol=TCS&days=5")).json()
        assert [c["close"] for c in found] == [16, 17, 18, 19, 20]
        assert (await system.http.get("/api/candles?symbol=NOPE")).status_code == 404


async def test_mail_goes_to_the_owner_and_failures_stay_quiet():
    sent = []

    class Post:
        def __init__(self, *args, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def login(self, user, password):
            if password == "wrong":
                raise smtplib.SMTPAuthenticationError(535, b"no")

        def send_message(self, message):
            sent.append(message)

    good = Mail("smtp", "me@example.com", "right", "", connect=Post)
    await good.send("TCS fell 6.1% (high)\nDown 6.1% today.")
    assert sent[0]["To"] == "me@example.com" and sent[0]["Subject"] == "News2Alert: TCS fell 6.1% (high)"
    assert await Mail("smtp", "me@example.com", "wrong", "", connect=Post).send("x") is False
    assert not Mail("smtp", "", "", "").on
    await good.send("Your code is 12345678.", to="ben@example.com", subject="Your code")
    assert sent[1]["To"] == "ben@example.com" and "Prices" not in sent[1].get_content()
