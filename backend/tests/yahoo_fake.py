"""Stands in for Yahoo's servers only. yfinance itself runs for real."""

import json
from datetime import datetime, timedelta

from yfinance.exceptions import YFRateLimitError

from news2alert.market.clock import IST

OPEN_AT = datetime(2026, 12, 21, 9, 15, tzinfo=IST)


def chart(yahoo: str, rows, last_time: datetime, price: float, prev_close=100.0, interval="1m", start=OPEN_AT, **meta):
    """rows: list of (open, high, low, close, volume); None values are what Yahoo sends for blanks."""
    step = timedelta(minutes=1) if interval == "1m" else timedelta(days=1)
    period = {
        "timezone": "IST",
        "gmtoffset": 19800,
        "start": int(OPEN_AT.timestamp()),
        "end": int(OPEN_AT.replace(hour=15, minute=30).timestamp()),
    }
    o, h, lo, c, v = (list(x) for x in zip(*rows, strict=True)) if rows else ([], [], [], [], [])
    return {
        "chart": {
            "error": None,
            "result": [
                {
                    "meta": {
                        "currency": "INR",
                        "symbol": yahoo,
                        "exchangeName": "NSI",
                        "instrumentType": "EQUITY",
                        "firstTradeDate": 820467900,
                        "regularMarketTime": int(last_time.timestamp()),
                        "gmtoffset": 19800,
                        "timezone": "IST",
                        "exchangeTimezoneName": "Asia/Kolkata",
                        "regularMarketPrice": price,
                        "chartPreviousClose": prev_close,
                        "previousClose": prev_close,
                        "scale": 3,
                        "priceHint": 2,
                        "currentTradingPeriod": {"pre": period, "regular": period, "post": period},
                        "tradingPeriods": [[period]],
                        "dataGranularity": interval,
                        "range": "1d",
                        "validRanges": ["1d", "5d", "1mo", "max"],
                        **meta,
                    },
                    "timestamp": [int((start + i * step).timestamp()) for i in range(len(rows))],
                    "indicators": {
                        "quote": [{"open": o, "high": h, "low": lo, "close": c, "volume": v}],
                        "adjclose": [{"adjclose": c}],
                    },
                }
            ],
        }
    }


def missing(yahoo: str):
    error = {"code": "Not Found", "description": "No data found, symbol may be delisted"}
    return {"chart": {"result": None, "error": error}}


class Response:
    def __init__(self, body):
        self.status_code, self.text = 200, json.dumps(body)

    def json(self):
        return json.loads(self.text)


class FakeYahoo:
    def __init__(self):
        self.charts: dict[str, object] = {}
        self.requests: list[str] = []

    def answer(self, url: str):
        yahoo = url.rsplit("/", 1)[-1]
        self.requests.append(yahoo)
        body = self.charts.get(yahoo, missing(yahoo))
        if isinstance(body, list):  # one answer after the other; the last one stays
            body = body.pop(0) if len(body) > 1 else body[0]
        if body == "429":
            raise YFRateLimitError()
        if isinstance(body, Exception):
            raise body
        return Response(body)
