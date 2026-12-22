"""What following the price part of the score would have earned, with Indian delivery costs."""

import math
from datetime import date

import numpy as np
from pydantic import BaseModel

from .engine import act

# Share delivery on NSE, checked on 21 Dec 2026 at zerodha.com/charges. Brokerage is zero there.
STT, EXCHANGE, SEBI, STAMP, GST = 0.001, 0.0000307, 0.000001, 0.00015, 0.18
DEPOSITORY = 15.34  # rupees for each sale
SLIPPAGE = 0.0005  # assumed gap between the price seen and the price paid
START = 100_000.0


def cost(value: float, sale: bool) -> float:
    levies = value * (EXCHANGE + SEBI)
    fixed = DEPOSITORY if sale else value * STAMP
    return value * (STT + SLIPPAGE) + levies * (1 + GST) + fixed


class Trade(BaseModel):
    bought: date
    buy_price: float
    sold: date | None  # None: still held on the last day
    sell_price: float
    profit: float  # rupees, after costs


class Result(BaseModel):
    days: list[date]
    strategy: list[float]
    hold: list[float]
    strategy_return: float
    hold_return: float
    strategy_fall: float  # deepest fall from a high, in percent
    hold_fall: float
    strategy_sharpe: float | None
    hold_sharpe: float | None
    costs: float
    time_invested: float
    trades: list[Trade]


def _fall(worth: np.ndarray) -> float:
    return float(100 * (worth / np.maximum.accumulate(worth) - 1).min())


def _sharpe(worth: np.ndarray) -> float | None:
    moves = np.diff(worth) / worth[:-1]
    spread = moves.std()
    return None if len(moves) < 60 or spread == 0 else round(float(moves.mean() / spread * math.sqrt(250)), 2)


def run(days: list[date], opens: np.ndarray, closes: np.ndarray, scores: np.ndarray, profile: str) -> Result:
    """Buys on BUY or ACCUMULATE, sells on REDUCE or SELL, always at the next day's opening price."""
    cash, shares, costs, held = START, 0, 0.0, 0
    trades: list[Trade] = []
    worth = np.empty(len(days))
    for i in range(len(days)):
        order = act(scores[i - 1], profile) if i else "HOLD"
        price = float(opens[i])
        if order in ("BUY", "ACCUMULATE") and not shares:
            shares = int(cash / (price * 1.002))
            if shares:
                paid = cost(shares * price, sale=False)
                cash -= shares * price + paid
                costs += paid
                trades.append(Trade(bought=days[i], buy_price=price, sold=None, sell_price=price, profit=-paid))
        elif order in ("REDUCE", "SELL") and shares:
            paid = cost(shares * price, sale=True)
            cash += shares * price - paid
            costs += paid
            last = trades[-1]
            last.sold, last.sell_price = days[i], price
            last.profit = round(last.profit + shares * (price - last.buy_price) - paid, 2)
            shares = 0
        held += shares > 0
        worth[i] = cash + shares * closes[i]
    if shares:
        last = trades[-1]
        last.sell_price = float(closes[-1])
        last.profit = round(last.profit + shares * (last.sell_price - last.buy_price), 2)
    count = int(START / (opens[0] * 1.002))
    spent = count * opens[0]
    hold = START - spent - cost(spent, sale=False) + count * closes
    return Result(
        days=days, strategy=worth.round(0).tolist(), hold=hold.round(0).tolist(),
        strategy_return=round(100 * (worth[-1] / START - 1), 1), hold_return=round(100 * (hold[-1] / START - 1), 1),
        strategy_fall=round(_fall(worth), 1), hold_fall=round(_fall(hold), 1),
        strategy_sharpe=_sharpe(worth), hold_sharpe=_sharpe(hold),
        costs=round(costs, 0), time_invested=round(100 * held / len(days), 0), trades=trades,
    )  # fmt: skip
