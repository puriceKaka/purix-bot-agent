"""Read closed bars from an already-open MT5 demo terminal and upload them to PURIX."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))

TIMEFRAMES: dict[str, str] = {"M1": "TIMEFRAME_M1", "M5": "TIMEFRAME_M5", "H1": "TIMEFRAME_H1"}
UPLOAD_BATCH_SIZE = 1000


def post_batch(api_base_url: str, token: str, payload: dict[str, Any]) -> dict[str, Any]:
    body = json.dumps(payload, allow_nan=False).encode("utf-8")
    request = urllib.request.Request(
        f"{api_base_url.rstrip('/')}/ingest/mt5",
        data=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Upload failed ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cannot reach the PURIX API: {exc.reason}") from exc


def symbol_payload(mt5: Any, broker_symbol: str, account: Any) -> dict[str, Any]:
    info = mt5.symbol_info(broker_symbol)
    if info is None:
        raise RuntimeError(f"MT5 has no symbol named {broker_symbol!r}.")
    cleaned_name = re.sub(r"[^A-Za-z0-9_-]", "", broker_symbol).upper()
    if not cleaned_name or len(cleaned_name) > 32:
        raise RuntimeError(f"Symbol {broker_symbol!r} cannot fit the existing 32-character canonical symbol field.")
    base = getattr(info, "currency_base", "") or None
    quote = getattr(info, "currency_profit", "") or None
    return {
        "canonical_name": cleaned_name,
        "broker_symbol": broker_symbol,
        "broker": getattr(account, "company", None) or None,
        "server": getattr(account, "server", None) or None,
        "base_currency": base,
        "quote_currency": quote,
        "digits": getattr(info, "digits", None),
        "point": getattr(info, "point", None),
        "contract_size": getattr(info, "trade_contract_size", None),
        "tick_size": getattr(info, "trade_tick_size", None),
        "tick_value": getattr(info, "trade_tick_value", None),
        "volume_min": getattr(info, "volume_min", None),
        "volume_step": getattr(info, "volume_step", None),
        "volume_max": getattr(info, "volume_max", None),
        "spread_floating": getattr(info, "spread_float", None),
    }


def run() -> int:
    parser = argparse.ArgumentParser(
        description="Read closed candles from the already logged-in MT5 demo terminal and save them to PURIX."
    )
    parser.add_argument("--symbols", required=True, help="Comma-separated MT5 broker symbols, e.g. EURUSD,GBPUSD")
    parser.add_argument("--timeframes", default="M5", help="Comma-separated M1, M5, H1; default: M5")
    parser.add_argument("--bars", type=int, default=1000, help="Closed bars to request per symbol/timeframe (1-50000)")
    args = parser.parse_args()

    api_base_url = os.getenv("PURIX_API_BASE_URL", "").strip()
    token = os.getenv("MT5_INGEST_TOKEN", "").strip()
    if not api_base_url or not token:
        parser.error("Set PURIX_API_BASE_URL and MT5_INGEST_TOKEN in collector/.env first.")
    if not api_base_url.startswith("https://"):
        parser.error("PURIX_API_BASE_URL must use HTTPS.")
    if not 1 <= args.bars <= 50000:
        parser.error("--bars must be between 1 and 50000.")

    symbols = [value.strip() for value in args.symbols.split(",") if value.strip()]
    timeframes = [value.strip().upper() for value in args.timeframes.split(",") if value.strip()]
    invalid_timeframes = set(timeframes) - set(TIMEFRAMES)
    if not symbols:
        parser.error("Specify at least one symbol.")
    if invalid_timeframes:
        parser.error(f"Unsupported timeframes: {', '.join(sorted(invalid_timeframes))}")

    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("MetaTrader5 package missing. Run: py -m pip install -r collector/requirements.txt", file=sys.stderr)
        return 2

    if not mt5.initialize():
        print(f"Could not connect to the local MT5 terminal: {mt5.last_error()}", file=sys.stderr)
        return 2

    try:
        account = mt5.account_info()
        terminal = mt5.terminal_info()
        if account is None or terminal is None or not getattr(terminal, "connected", False):
            print("MT5 terminal is not logged in and connected. Open the demo account, then retry.", file=sys.stderr)
            return 2
        if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
            print(
                "Safety stop: MT5 does not identify this as a demo account. No data uploaded.",
                file=sys.stderr,
            )
            return 2

        total_inserted = 0
        for broker_symbol in symbols:
            if not mt5.symbol_select(broker_symbol, True):
                print(f"Skipping {broker_symbol}: MT5 could not select it ({mt5.last_error()}).", file=sys.stderr)
                continue
            symbol = symbol_payload(mt5, broker_symbol, account)
            for timeframe in timeframes:
                rates = mt5.copy_rates_from_pos(broker_symbol, getattr(mt5, TIMEFRAMES[timeframe]), 1, args.bars)
                if rates is None:
                    print(
                        f"Skipping {broker_symbol} {timeframe}: MT5 returned no history ({mt5.last_error()}).",
                        file=sys.stderr,
                    )
                    continue
                if len(rates) == 0:
                    print(f"No closed {timeframe} bars available for {broker_symbol}.")
                    continue

                all_bars = [
                    {
                        "source_timestamp": int(rate["time"]),
                        "open": float(rate["open"]),
                        "high": float(rate["high"]),
                        "low": float(rate["low"]),
                        "close": float(rate["close"]),
                        "tick_volume": int(rate["tick_volume"]),
                        "spread_points": int(rate["spread"]),
                        "real_volume": int(rate["real_volume"]),
                    }
                    for rate in rates
                ]
                for start in range(0, len(all_bars), UPLOAD_BATCH_SIZE):
                    payload = {
                        "symbol": symbol,
                        "timeframe": timeframe,
                        "bars": all_bars[start : start + UPLOAD_BATCH_SIZE],
                        "source_metadata": {
                            "collector": "PURIX Windows read-only MT5 collector",
                            "timestamp_convention": "MT5 source epoch; broker timezone interpretation not verified",
                            "closed_bars_only": True,
                            "demo_account_verified": True,
                        },
                    }
                    response = post_batch(api_base_url, token, payload)
                    total_inserted += response["rows_inserted"]
                    print(
                        f"{broker_symbol} {timeframe}: received {response['rows_received']}, "
                        f"saved {response['rows_inserted']}, duplicates {response['rows_duplicate']} "
                        f"(timestamp interpretation unverified)."
                    )
        print(f"Done. {total_inserted} new raw bars saved. No orders were sent.")
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    raise SystemExit(run())
