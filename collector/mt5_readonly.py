"""Read closed bars from an already-open MT5 demo terminal and upload them to PURIX."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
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
        # MT5 exposes the chart construction mode: Bid or Last. Keep the raw
        # value so the API can assign a price basis only when it is explicit.
        "chart_mode": getattr(info, "chart_mode", None),
    }


def collect_once(
    mt5: Any,
    account: Any,
    symbols: list[str],
    timeframes: list[str],
    bars: int,
    api_base_url: str,
    token: str,
    last_uploaded: dict[tuple[str, str], int],
) -> int:
    inserted_total = 0
    for broker_symbol in symbols:
        if not mt5.symbol_select(broker_symbol, True):
            print(f"Skipping {broker_symbol}: MT5 could not select it ({mt5.last_error()}).", file=sys.stderr)
            continue
        symbol = symbol_payload(mt5, broker_symbol, account)
        for timeframe in timeframes:
            rates = mt5.copy_rates_from_pos(broker_symbol, getattr(mt5, TIMEFRAMES[timeframe]), 1, bars)
            if rates is None:
                print(
                    f"Skipping {broker_symbol} {timeframe}: MT5 returned no history ({mt5.last_error()}).",
                    file=sys.stderr,
                )
                continue
            key = (broker_symbol, timeframe)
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
            if key in last_uploaded:
                all_bars = [bar for bar in all_bars if bar["source_timestamp"] > last_uploaded[key]]
            if not all_bars:
                continue

            for start in range(0, len(all_bars), UPLOAD_BATCH_SIZE):
                payload = {
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "bars": all_bars[start : start + UPLOAD_BATCH_SIZE],
                    "source_metadata": {
                        "collector": "PURIX Windows read-only MT5 collector",
                        "timestamp_convention": "UTC per official MetaTrader 5 Python API documentation",
                        "timestamp_source": "MT5 rates time field",
                        "chart_mode": symbol.get("chart_mode"),
                        "closed_bars_only": True,
                        "demo_account_verified": True,
                    },
                }
                response = post_batch(api_base_url, token, payload)
                inserted_total += response["rows_inserted"]
                print(
                    f"{broker_symbol} {timeframe}: received {response['rows_received']}, "
                    f"saved {response['rows_inserted']}, duplicates {response['rows_duplicate']} "
                    "(closed bars; no orders sent)."
                )
            # Advance only after every batch was accepted. A retry is safe because
            # the API deduplicates source bars by symbol, timeframe, and timestamp.
            last_uploaded[key] = max(bar["source_timestamp"] for bar in all_bars)
    return inserted_total


def run() -> int:
    parser = argparse.ArgumentParser(
        description="Read closed candles from the already logged-in MT5 demo terminal and save them to PURIX."
    )
    parser.add_argument("--symbols", required=True, help="Comma-separated MT5 broker symbols, e.g. EURUSD,GBPUSD")
    parser.add_argument("--timeframes", default="M5", help="Comma-separated M1, M5, H1; default: M5")
    parser.add_argument("--bars", type=int, default=1000, help="Closed bars to request per symbol/timeframe (1-50000)")
    parser.add_argument("--watch", action="store_true", help="Keep polling MT5 and uploading newly closed bars")
    parser.add_argument(
        "--interval-seconds", type=int, default=30, help="Delay between --watch polls (minimum 5; default: 30)"
    )
    args = parser.parse_args()

    api_base_url = os.getenv("PURIX_API_BASE_URL", "").strip()
    token = os.getenv("MT5_INGEST_TOKEN", "").strip()
    if not api_base_url or not token:
        parser.error("Set PURIX_API_BASE_URL and MT5_INGEST_TOKEN in collector/.env first.")
    if not api_base_url.startswith("https://"):
        parser.error("PURIX_API_BASE_URL must use HTTPS.")
    if not 1 <= args.bars <= 50000:
        parser.error("--bars must be between 1 and 50000.")
    if args.interval_seconds < 5:
        parser.error("--interval-seconds must be at least 5.")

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

    try:
        last_uploaded: dict[tuple[str, str], int] = {}
        while True:
            terminal = mt5.terminal_info()
            if terminal is None or not getattr(terminal, "connected", False):
                mt5.shutdown()
                if not mt5.initialize():
                    print(f"MT5 connection unavailable: {mt5.last_error()}", file=sys.stderr)
                    if not args.watch:
                        return 2
                    time.sleep(args.interval_seconds)
                    continue

            account = mt5.account_info()
            if account is None or account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
                print("Safety stop: MT5 does not identify an active demo account. No data uploaded.", file=sys.stderr)
                if not args.watch:
                    return 2
            else:
                try:
                    inserted = collect_once(
                        mt5, account, symbols, timeframes, args.bars, api_base_url, token, last_uploaded
                    )
                    if not args.watch:
                        print(f"Done. {inserted} new raw bars saved. No orders were sent.")
                        return 0
                    if inserted == 0:
                        print("No newly closed bars. Waiting for the next poll.")
                except RuntimeError as exc:
                    print(f"Collection cycle failed: {exc}", file=sys.stderr)
                    if not args.watch:
                        return 1

            if not args.watch:
                return 0
            time.sleep(args.interval_seconds)
    except KeyboardInterrupt:
        print("Collector stopped by user. No orders were sent.")
        return 0
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    raise SystemExit(run())
