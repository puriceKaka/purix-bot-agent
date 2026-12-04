"""Fail-closed MT5 position sizing preflight.

This module calculates a candidate volume only. It never submits, modifies, or
closes orders. Callers must supply measured per-lot commission and slippage
buffers in the account currency; missing cost data rejects the calculation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

RISK_PCT = 0.0025
MAX_FREE_MARGIN_FRACTION = 0.80
MAX_QUOTE_AGE_SECONDS = 60


@dataclass(frozen=True)
class SizingResult:
    status: str
    reason: str
    equity: float | None = None
    loss_per_lot: float | None = None
    per_lot_cost: float | None = None
    risk_amount: float | None = None
    raw_lots: float | None = None
    lots: float | None = None
    margin_needed: float | None = None


def _finite_positive(value: Any) -> bool:
    try:
        return math.isfinite(float(value)) and float(value) > 0
    except (TypeError, ValueError):
        return False


def _floor_volume(raw_lots: float, step: float) -> float:
    """Floor volume to broker step with decimal-safe handling."""
    precision = max(0, min(12, int(math.ceil(-math.log10(step))) + 2))
    return round(math.floor((raw_lots + step * 1e-10) / step) * step, precision)


def calculate_candidate_size(
    mt5: Any,
    *,
    symbol: str,
    side: int,
    entry: float,
    stop: float,
    commission_per_lot: float | None,
    slippage_per_lot: float | None,
    max_lots_hard_cap: float,
    max_quote_age_seconds: int = MAX_QUOTE_AGE_SECONDS,
) -> SizingResult:
    """Return a candidate volume or a fail-closed SKIP/HALT result.

    Cost inputs are round-trip estimates per one lot in account currency and
    must be measured by the caller. This function does not claim execution
    safety and must not be treated as authorization to place an order.
    """
    def halt(reason: str) -> SizingResult:
        return SizingResult("HALT", reason)

    def skip(reason: str, **values: float) -> SizingResult:
        return SizingResult("SKIP", reason, **values)

    try:
        entry = float(entry)
        stop = float(stop)
        if not math.isfinite(entry) or not math.isfinite(stop):
            return halt("entry/stop is not finite")
        if stop == entry:
            return skip("stop equals entry")
        if (side == mt5.ORDER_TYPE_BUY and stop >= entry) or (
            side == mt5.ORDER_TYPE_SELL and stop <= entry
        ):
            return halt("stop is on the wrong side of entry")
        if side not in (mt5.ORDER_TYPE_BUY, mt5.ORDER_TYPE_SELL):
            return halt("unsupported order side")

        if not mt5.symbol_select(symbol, True):
            return halt("symbol unavailable")
        info = mt5.symbol_info(symbol)
        account = mt5.account_info()
        tick = mt5.symbol_info_tick(symbol)
        if info is None or account is None or tick is None:
            return halt("MT5 symbol, account, or quote data unavailable")

        equity = float(account.equity)
        free_margin = float(account.margin_free)
        if not _finite_positive(equity) or not math.isfinite(free_margin) or free_margin < 0:
            return halt("account equity/free margin invalid")

        tick_time = getattr(tick, "time", None)
        if tick_time is None or not _finite_positive(tick_time):
            return halt("broker quote timestamp unavailable")
        quote_age = mt5_time_now() - float(tick_time)
        if quote_age < -5 or quote_age > max_quote_age_seconds:
            return halt("broker quote is stale or clock offset is invalid")

        if commission_per_lot is None or slippage_per_lot is None:
            return halt("commission/slippage cost inputs are not measured")
        commission = float(commission_per_lot)
        slippage = float(slippage_per_lot)
        if not math.isfinite(commission) or not math.isfinite(slippage) or commission < 0 or slippage < 0:
            return halt("commission/slippage cost inputs invalid")

        loss = mt5.order_calc_profit(side, symbol, 1.0, entry, stop)
        if loss is None or not math.isfinite(float(loss)) or float(loss) >= 0:
            return halt("MT5 stop-loss calculation failed or did not produce a loss")
        loss_per_lot = abs(float(loss))
        per_lot_cost = loss_per_lot + commission + slippage
        if not _finite_positive(per_lot_cost):
            return halt("total per-lot risk cost invalid")

        risk_amount = equity * RISK_PCT
        raw_lots = risk_amount / per_lot_cost
        if not _finite_positive(raw_lots):
            return halt("calculated raw volume is invalid")
        volume_step = float(info.volume_step)
        volume_min = float(info.volume_min)
        volume_max = float(info.volume_max)
        if not _finite_positive(volume_step) or not _finite_positive(volume_min) or not _finite_positive(volume_max):
            return halt("broker volume limits are invalid")
        if not _finite_positive(max_lots_hard_cap):
            return halt("MAX_LOTS_HARD_CAP is missing or invalid")

        capped_raw_lots = min(raw_lots, volume_max, float(max_lots_hard_cap))
        lots = _floor_volume(capped_raw_lots, volume_step)
        base = {
            "equity": equity,
            "loss_per_lot": loss_per_lot,
            "per_lot_cost": per_lot_cost,
            "risk_amount": risk_amount,
            "raw_lots": raw_lots,
        }
        if lots < volume_min:
            return skip("size below broker minimum; no trade", **base, lots=lots)

        margin_needed = mt5.order_calc_margin(side, symbol, lots, entry)
        if margin_needed is None or not math.isfinite(float(margin_needed)) or float(margin_needed) < 0:
            return skip("margin calculation failed", **base, lots=lots)
        margin_needed = float(margin_needed)
        if margin_needed > free_margin * MAX_FREE_MARGIN_FRACTION:
            return skip("insufficient free margin", **base, lots=lots, margin_needed=margin_needed)

        return SizingResult(
            "READY_FOR_REVIEW",
            "candidate size calculated; this does not authorize or place an order",
            **base,
            lots=lots,
            margin_needed=margin_needed,
        )
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        return halt(f"invalid MT5 sizing data: {type(exc).__name__}")


def mt5_time_now() -> float:
    """Use a tick-independent UTC clock for quote age comparison."""
    from datetime import UTC, datetime

    return datetime.now(UTC).timestamp()
