#!/usr/bin/env python3
"""
US Equities Momentum Bot for predicted.gg paper trading.

Symbols: SPY, QQQ, AAPL, MSFT, NVDA
Signal: Blended momentum (60% 5-session + 40% 20-session return from daily closes)
Hold only positive momentum.
Inverse-volatility weights, gross exposure cap 30% equity, single name cap 8%.
Market orders, asset_class=stock, time_in_force=day, tagged client_order_id=mf1.<commit8>.<n>
Rebalance only when drift > 1% equity, min trade $500.
Dry-run default; --live required to place orders.
API key from env CT_API_KEY, base https://api.predicted.gg
Close-out mode: --close sells all positions.

Closed race equity: 99965.19
"""
import argparse
import hashlib
import json
import os
import statistics
import sys
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any


SYMBOLS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]
API_BASE = "https://api.predicted.gg"
GROSS_EXPOSURE_CAP = 0.30
SINGLE_NAME_CAP = 0.08
DRIFT_THRESHOLD = 0.01
MIN_TRADE_USD = 500.0
MOMENTUM_SHORT_WEIGHT = 0.60
MOMENTUM_LONG_WEIGHT = 0.40
MOMENTUM_SHORT_WINDOW = 5
MOMENTUM_LONG_WINDOW = 20


def get_commit_hash() -> str:
    """Get short git commit hash (8 chars)."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()
    except Exception:
        return "00000000"


def fetch_daily_closes(symbol: str, api_key: str, lookback: int = 30) -> list[float]:
    """Fetch daily close prices for a symbol from predicted.gg."""
    url = f"{API_BASE}/v1/marketdata/{symbol}/candles?interval=1d&limit={lookback}"
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {api_key}")
    req.add_header("Accept", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} fetching {symbol}: {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error fetching {symbol}: {e}")

    # Expected format: list of {close: float, ...} or similar
    closes = []
    for item in data:
        if isinstance(item, dict) and "close" in item:
            closes.append(float(item["close"]))
        elif isinstance(item, (int, float)):
            closes.append(float(item))
    return closes


def calculate_momentum(closes: list[float]) -> float:
    """Calculate blended momentum: 60% 5-day + 40% 20-day return."""
    if len(closes) < MOMENTUM_LONG_WINDOW + 1:
        return 0.0

    # Most recent first? Assume chronological order (oldest first)
    # Return = (last / first) - 1 over window
    short_ret = (closes[-1] / closes[-MOMENTUM_SHORT_WINDOW - 1]) - 1.0
    long_ret = (closes[-1] / closes[-MOMENTUM_LONG_WINDOW - 1]) - 1.0
    return MOMENTUM_SHORT_WEIGHT * short_ret + MOMENTUM_LONG_WEIGHT * long_ret


def calculate_volatility(closes: list[float]) -> float:
    """Calculate annualized volatility from daily returns."""
    if len(closes) < 2:
        return 1.0
    returns = [(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes))]
    if len(returns) < 2:
        return 1.0
    daily_vol = statistics.stdev(returns)
    return daily_vol * (252 ** 0.5)  # annualized


def get_account_equity(api_key: str) -> float:
    """Fetch account equity from predicted.gg."""
    url = f"{API_BASE}/v1/account"
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {api_key}")
    req.add_header("Accept", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} fetching account: {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error fetching account: {e}")

    # Expected: {"equity": "12345.67", ...}
    equity = data.get("equity") or data.get("portfolio_value") or data.get("cash")
    if equity is None:
        raise RuntimeError(f"Unexpected account response: {data}")
    return float(equity)


def get_positions(api_key: str) -> dict[str, float]:
    """Fetch current positions as {symbol: qty}."""
    url = f"{API_BASE}/v1/positions"
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {api_key}")
    req.add_header("Accept", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} fetching positions: {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error fetching positions: {e}")

    positions = {}
    for item in data:
        symbol = item.get("symbol")
        qty = item.get("qty") or item.get("quantity")
        if symbol and qty:
            positions[symbol] = float(qty)
    return positions


def get_current_prices(symbols: list[str], api_key: str) -> dict[str, float]:
    """Fetch current prices for symbols."""
    prices = {}
    for symbol in symbols:
        url = f"{API_BASE}/v1/marketdata/{symbol}/quote"
        req = urllib.request.Request(url)
        req.add_header("Authorization", f"Bearer {api_key}")
        req.add_header("Accept", "application/json")

        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as e:
            body = e.read().decode() if e.fp else ""
            print(f"Warning: HTTP {e.code} fetching quote for {symbol}: {body}", file=sys.stderr)
            continue
        except urllib.error.URLError as e:
            print(f"Warning: Network error fetching quote for {symbol}: {e}", file=sys.stderr)
            continue

        price = data.get("last") or data.get("price") or data.get("close")
        if price is not None:
            prices[symbol] = float(price)
    return prices


def place_order(
    api_key: str,
    symbol: str,
    qty: float,
    side: str,
    client_order_id: str,
    live: bool = False,
) -> dict[str, Any] | None:
    """Place a market order. Returns order response or None if dry-run."""
    if not live:
        print(f"[DRY-RUN] {side.upper()} {qty:.4f} {symbol} @ market (cid={client_order_id})")
        return {"dry_run": True, "client_order_id": client_order_id}

    url = f"{API_BASE}/v1/orders"
    payload = {
        "symbol": symbol,
        "qty": str(qty),
        "side": side,
        "type": "market",
        "time_in_force": "day",
        "asset_class": "stock",
        "client_order_id": client_order_id,
    }
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Authorization", f"Bearer {api_key}")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        raise RuntimeError(f"HTTP {e.code} placing order: {body}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error placing order: {e}")


def close_all_positions(api_key: str, live: bool) -> None:
    """Sell all current positions."""
    positions = get_positions(api_key)
    prices = get_current_prices(list(positions.keys()), api_key)
    commit8 = get_commit_hash()

    for i, (symbol, qty) in enumerate(positions.items()):
        if qty <= 0:
            continue
        price = prices.get(symbol)
        if price is None:
            print(f"Warning: no price for {symbol}, skipping close", file=sys.stderr)
            continue
        cid = f"mf1:{commit8}.close{i}"
        print(f"Closing {qty:.4f} {symbol} @ ~${price:.2f}")
        place_order(api_key, symbol, qty, "sell", cid, live=live)


def rebalance(api_key: str, live: bool) -> None:
    """Calculate target weights and rebalance."""
    # Fetch data for all symbols
    print("Fetching market data...")
    all_closes = {}
    all_vols = {}
    momentums = {}

    for symbol in SYMBOLS:
        closes = fetch_daily_closes(symbol, api_key, lookback=30)
        if len(closes) < MOMENTUM_LONG_WINDOW + 1:
            print(f"Warning: insufficient data for {symbol} ({len(closes)} bars)")
            momentums[symbol] = 0.0
            all_vols[symbol] = 1.0
            continue
        all_closes[symbol] = closes
        momentums[symbol] = calculate_momentum(closes)
        all_vols[symbol] = calculate_volatility(closes)

    # Keep only positive momentum
    positive_symbols = [s for s, m in momentums.items() if m > 0]
    if not positive_symbols:
        print("No positive momentum symbols. Going to cash.")
        target_weights = {s: 0.0 for s in SYMBOLS}
    else:
        # Inverse-volatility weights
        inv_vols = {s: 1.0 / all_vols[s] for s in positive_symbols}
        total_inv_vol = sum(inv_vols.values())
        raw_weights = {s: inv_vols[s] / total_inv_vol for s in positive_symbols}

        # Apply single-name cap
        for s in raw_weights:
            if raw_weights[s] > SINGLE_NAME_CAP:
                raw_weights[s] = SINGLE_NAME_CAP

        # Scale to gross exposure cap
        total_weight = sum(raw_weights.values())
        if total_weight > GROSS_EXPOSURE_CAP:
            scale = GROSS_EXPOSURE_CAP / total_weight
            for s in raw_weights:
                raw_weights[s] *= scale

        target_weights = {s: raw_weights.get(s, 0.0) for s in SYMBOLS}

    print("Momentum:", {s: f"{momentums[s]:.4f}" for s in SYMBOLS})
    print("Target weights:", {s: f"{target_weights[s]:.4f}" for s in SYMBOLS})

    # Current portfolio
    equity = get_account_equity(api_key)
    positions = get_positions(api_key)
    prices = get_current_prices(SYMBOLS, api_key)

    current_values = {s: positions.get(s, 0.0) * prices.get(s, 0.0) for s in SYMBOLS}
    current_weights = {s: v / equity if equity > 0 else 0.0 for s, v in current_values.items()}

    print(f"Equity: ${equity:.2f}")
    print("Current weights:", {s: f"{current_weights[s]:.4f}" for s in SYMBOLS})

    # Check drift and generate trades
    trades = []
    commit8 = get_commit_hash()
    trade_seq = 0

    for symbol in SYMBOLS:
        target_w = target_weights[symbol]
        current_w = current_weights.get(symbol, 0.0)
        drift = abs(target_w - current_w)

        if drift <= DRIFT_THRESHOLD:
            continue

        target_value = target_w * equity
        current_value = current_values.get(symbol, 0.0)
        trade_value = target_value - current_value

        if abs(trade_value) < MIN_TRADE_USD:
            continue

        price = prices.get(symbol)
        if price is None or price <= 0:
            print(f"Warning: no valid price for {symbol}, skipping")
            continue

        trade_qty = trade_value / price
        side = "buy" if trade_qty > 0 else "sell"
        trade_qty = abs(trade_qty)

        cid = f"mf1:{commit8}.{trade_seq}"
        trade_seq += 1
        trades.append((symbol, trade_qty, side, cid, trade_value))

    if not trades:
        print("No trades needed (drift within threshold or below min trade size)")
        return

    print("\nPlanned trades:")
    for symbol, qty, side, cid, value in trades:
        print(f"  {side.upper()} {qty:.4f} {symbol} (${value:.2f}) cid={cid}")

    if not live:
        print("\nDRY-RUN MODE: Use --live to execute trades")
        return

    print("\nExecuting trades...")
    for symbol, qty, side, cid, _ in trades:
        try:
            resp = place_order(api_key, symbol, qty, side, cid, live=True)
            print(f"  Order placed: {resp.get('id', resp.get('client_order_id', cid))}")
        except Exception as e:
            print(f"  ERROR placing {side} {symbol}: {e}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="US Equities Momentum Bot for predicted.gg")
    parser.add_argument("--live", action="store_true", help="Place real orders (default: dry-run)")
    parser.add_argument("--close", action="store_true", help="Close all positions and exit")
    args = parser.parse_args()

    api_key = os.environ.get("CT_API_KEY")
    if not api_key:
        print("Error: CT_API_KEY environment variable not set", file=sys.stderr)
        return 1

    try:
        if args.close:
            print("Closing all positions...")
            close_all_positions(api_key, live=args.live)
        else:
            rebalance(api_key, live=args.live)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())