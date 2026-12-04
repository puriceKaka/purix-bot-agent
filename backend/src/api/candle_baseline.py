"""Exploratory candle-movement baseline. This module never places orders."""

from __future__ import annotations

from datetime import datetime
from math import floor
from typing import Any


def _ema(values: list[float], period: int) -> list[float | None]:
    output: list[float | None] = [None] * len(values)
    if len(values) < period:
        return output
    value = sum(values[:period]) / period
    output[period - 1] = value
    alpha = 2 / (period + 1)
    for index in range(period, len(values)):
        value = values[index] * alpha + value * (1 - alpha)
        output[index] = value
    return output


def _metrics(trades: list[dict[str, Any]]) -> dict[str, float | int | None]:
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    wins = 0
    gross_profit = 0.0
    gross_loss = 0.0
    for trade in trades:
        result = float(trade["return_fraction"])
        equity *= 1 + result
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak)
        if result > 0:
            wins += 1
            gross_profit += result
        elif result < 0:
            gross_loss += abs(result)
    return {
        "trade_count": len(trades),
        "win_rate_pct": round(wins * 100 / len(trades), 2) if trades else None,
        "compounded_return_pct": round((equity - 1) * 100, 4),
        "max_drawdown_pct": round(max_drawdown * 100, 4),
        "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss else None,
    }


def evaluate_candle_baseline(
    bars: list[dict[str, Any]],
    *,
    point: float,
    symbol: str,
    timeframe: str,
) -> dict[str, Any]:
    """Evaluate a fixed 20/50 EMA trend and candle-direction rule on a holdout."""
    bar_count = len(bars)
    minimum_bars = 150
    if bar_count < minimum_bars:
        return {
            "status": "insufficient_data",
            "symbol": symbol,
            "timeframe": timeframe,
            "clean_bars": bar_count,
            "minimum_bars": minimum_bars,
            "message": f"Need at least {minimum_bars} clean bars; currently have {bar_count}.",
        }
    if any(bar.get("spread_points") is None for bar in bars):
        return {
            "status": "blocked_missing_spread",
            "symbol": symbol,
            "timeframe": timeframe,
            "clean_bars": bar_count,
            "message": "Spread observations are incomplete; cost-adjusted results were not calculated.",
        }

    closes = [float(bar["close"]) for bar in bars]
    fast = _ema(closes, 20)
    slow = _ema(closes, 50)
    split = floor(bar_count * 0.7)
    positions: list[dict[str, Any]] = []
    position: dict[str, Any] | None = None

    def close_position(exit_index: int, exit_price: float) -> None:
        nonlocal position
        if position is None:
            return
        positions.append(
            {
                "side": position["side"],
                "entry_index": position["entry_index"],
                "exit_index": exit_index,
                "entry_price": position["entry_price"],
                "exit_price": exit_price,
                "entry_spread": position["entry_spread"],
                "exit_spread": float(bars[exit_index].get("spread_points") or 0),
            }
        )
        position = None

    # The signal uses bar i's close and can only transact at bar i+1's open.
    for signal_index in range(max(49, split), bar_count - 1):
        fast_value = fast[signal_index]
        slow_value = slow[signal_index]
        if fast_value is None or slow_value is None:
            continue
        candle = bars[signal_index]
        if fast_value > slow_value and closes[signal_index] > float(candle["open"]):
            desired_side = 1
        elif fast_value < slow_value and closes[signal_index] < float(candle["open"]):
            desired_side = -1
        else:
            desired_side = 0

        execution_index = signal_index + 1
        if position is not None and desired_side != position["side"]:
            close_position(execution_index, float(bars[execution_index]["open"]))
        if position is None and desired_side:
            position = {
                "side": desired_side,
                "entry_index": execution_index,
                "entry_price": float(bars[execution_index]["open"]),
                "entry_spread": float(bars[signal_index].get("spread_points") or 0),
            }

    if position is not None:
        close_position(bar_count - 1, float(bars[-1]["close"]))

    scenarios: dict[str, Any] = {}
    for multiplier in (1.0, 1.5, 2.0, 3.0):
        cost_adjusted: list[dict[str, Any]] = []
        for trade in positions:
            entry = trade["entry_price"]
            exit_price = trade["exit_price"]
            entry_cost = trade["entry_spread"] * point * multiplier
            exit_cost = trade["exit_spread"] * point * multiplier
            if trade["side"] > 0:
                result = (exit_price - entry - entry_cost) / (entry + entry_cost)
            else:
                result = (entry - exit_price - exit_cost) / entry
            cost_adjusted.append({"return_fraction": result})
        scenarios[f"{multiplier:g}x_spread"] = _metrics(cost_adjusted)

    start_time = bars[split]["time"]
    end_time = bars[-1]["time"]
    if isinstance(start_time, datetime):
        start_time = start_time.isoformat()
    if isinstance(end_time, datetime):
        end_time = end_time.isoformat()
    return {
        "status": "research_only",
        "symbol": symbol,
        "timeframe": timeframe,
        "clean_bars": bar_count,
        "training_bars": split,
        "holdout_bars": bar_count - split,
        "holdout_from": start_time,
        "holdout_to": end_time,
        "rule": (
            "Long when close > open and EMA20 > EMA50; short when close < open and EMA20 < EMA50; "
            "otherwise flat. Exit and enter at the next bar open."
        ),
        "cost_basis": (
            "Observed MT5 spread_points multiplied by the source-reported symbol point; broker units are not "
            "independently verified. Slippage, commission, swaps, and execution delay are not included."
        ),
        "scenarios": scenarios,
        "message": (
            "Exploratory holdout results only. No pass/fail threshold is configured; "
            "this is not an approved or deployable strategy."
        ),
    }
