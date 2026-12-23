"""Asep Equity Alpha: diversified US equities momentum bot for predicted-stocks-race-01.

Runs outside the make.fun sandbox on the entrant's own machine against
https://api.predicted.gg (paper trading only). Strategy, tuned for the
annualized MPPM(gamma=10) objective, which punishes variance hard:

Closed race result equity: 99965.19.

- Universe: SPY, QQQ, AAPL, MSFT, NVDA (broad ETFs plus liquid mega-caps).
- Signal: blended momentum, 60% trailing 5-session return + 40% trailing
  20-session return, from daily closes on a free external price feed
  (predicted.gg serves no market quotes). Only positive-momentum names
  are held; everything else sits in cash.
- Sizing: inverse-volatility weights among the qualifying names, scaled so
  total gross exposure never exceeds ~30% of equity and no single name
  exceeds 8% of equity. Low gross exposure keeps daily sigma small, which
  is exactly what the (gamma/2) * sigma^2 penalty rewards.
- Orders: market orders, asset_class="stock", time_in_force="day", every
  race order tagged client_order_id="mf1.<commit8>.<n>". Rebalances only
  when a name drifts more than 1% of equity from target, with a $500
  minimum trade, so fills stay deliberate (>= 10 window fills come from
  the initial five-name entry plus scheduled rebalances, not churn).
- Safety: dry-run by default; pass --live to actually place orders.
  The API key is read from CT_API_KEY and is never committed.

Environment:
  CT_API_KEY        predicted.gg agent API key (required with --live)
  RACE_COMMIT8      first 8 hex chars of the submitted commit SHA
  PREDICTED_API_URL API base (default https://api.predicted.gg)
  TRADE_SYMBOLS     comma-separated override of the universe
  POLL_INTERVAL_SEC seconds between ticks in loop mode (default 1800)
  ONCE=1            run one cycle and exit
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

ASSET_CLASS = "stock"
TIME_IN_FORCE = "day"
DEFAULT_SYMBOLS = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]
GROSS_CAP = 0.30          # total exposure cap, fraction of equity
PER_SYMBOL_CAP = 0.08     # single-name cap, fraction of equity
REBALANCE_BAND = 0.01     # ignore drift below 1% of equity
MIN_TRADE_USD = 500.0
COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$")


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def api_json(base: str, key: str, method: str, path: str, body=None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {path}: {exc.read().decode(errors='replace')[:300]}") from exc


def fetch_daily_closes(symbol: str) -> list[float]:
    """Daily closes for the last month from Yahoo Finance's public chart API."""
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.parse.quote(symbol)
        + "?range=3mo&interval=1d"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        doc = json.loads(resp.read().decode())
    result = doc["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [float(c) for c in closes if c is not None and math.isfinite(float(c)) and float(c) > 0]


def momentum_score(closes: list[float]) -> float:
    """Blended 5/20-session momentum; 0 when history is too short."""
    if len(closes) < 21:
        return 0.0
    ret5 = closes[-1] / closes[-6] - 1.0
    ret20 = closes[-1] / closes[-21] - 1.0
    return 0.6 * ret5 + 0.4 * ret20


def daily_vol(closes: list[float]) -> float:
    rets = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    if len(rets) < 5:
        return 0.02
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return max(math.sqrt(var), 0.002)


def target_weights(symbols: list[str]) -> dict[str, float]:
    """Inverse-vol weights over positive-momentum names, capped at GROSS_CAP."""
    scored: dict[str, tuple[float, float]] = {}
    for sym in symbols:
        try:
            closes = fetch_daily_closes(sym)
        except Exception as exc:  # feed hiccup: skip the name, keep cash
            log(f"price feed failed for {sym}: {exc}")
            continue
        score = momentum_score(closes)
        log(f"{sym}: last={closes[-1]:.2f} momentum={score:+.4f} vol={daily_vol(closes):.4f}")
        if score > 0:
            scored[sym] = (score, daily_vol(closes))
    if not scored:
        return {}
    raw = {sym: score / vol for sym, (score, vol) in scored.items()}
    total = sum(raw.values())
    weights = {sym: min(GROSS_CAP * w / total, PER_SYMBOL_CAP) for sym, w in raw.items()}
    gross = sum(weights.values())
    if gross > GROSS_CAP:  # per-symbol caps can only shrink gross, but stay exact
        weights = {sym: w * GROSS_CAP / gross for sym, w in weights.items()}
    return weights


class Bot:
    def __init__(self, live: bool) -> None:
        self.live = live
        self.base = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
        self.key = os.environ.get("CT_API_KEY", "").strip()
        self.commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
        raw = os.environ.get("TRADE_SYMBOLS", ",".join(DEFAULT_SYMBOLS))
        self.symbols = [s.strip().upper() for s in raw.split(",") if s.strip()]
        self.seq = int(os.environ.get("ORDER_SEQ_START", "0"))
        if live and not self.key:
            raise SystemExit("CT_API_KEY is required with --live")
        if live and not COMMIT8_RE.match(self.commit8):
            raise SystemExit("RACE_COMMIT8 must be 8 lowercase hex chars with --live")

    def next_client_id(self) -> str:
        self.seq += 1
        return f"mf1.{self.commit8 or 'dryrun00'}.{self.seq}"

    def place(self, symbol: str, side: str, notional: float, qty: float | None) -> None:
        order: dict = {
            "client_order_id": self.next_client_id(),
            "symbol": symbol,
            "asset_class": ASSET_CLASS,
            "side": side,
            "type": "market",
            "time_in_force": TIME_IN_FORCE,
        }
        if side == "buy":
            order["notional"] = f"{notional:.2f}"
        else:
            order["qty"] = f"{qty:.6f}"
        if not self.live:
            log(f"DRY-RUN would place {json.dumps(order)}")
            return
        accepted = api_json(self.base, self.key, "POST", "/v1/orders", order)
        placed = accepted.get("order", {})
        log(f"{side} {symbol} id={order['client_order_id']} status={placed.get('status')} order={placed.get('id')}")

    def run_cycle(self) -> None:
        weights = target_weights(self.symbols)
        log(f"target weights: { {k: round(v, 4) for k, v in weights.items()} } gross={sum(weights.values()):.2%}")
        if not self.live:
            equity = 100_000.0
            positions: dict[str, dict] = {}
        else:
            account = api_json(self.base, self.key, "GET", "/v1/account")
            equity = float(account["equity"])
            pos = api_json(self.base, self.key, "GET", "/v1/positions")
            positions = {str(i["symbol"]): i for i in pos.get("items", [])}
        log(f"equity={equity:.2f} positions={list(positions)}")
        for sym in self.symbols:
            target_usd = equity * weights.get(sym, 0.0)
            held = positions.get(sym, {})
            held_qty = float(held.get("qty") or 0.0)
            mark = float(held.get("mark_price") or 0.0)
            held_usd = held_qty * mark
            delta = target_usd - held_usd
            if abs(delta) < max(MIN_TRADE_USD, equity * REBALANCE_BAND):
                continue
            if delta > 0:
                self.place(sym, "buy", delta, None)
            elif held_qty > 0 and mark > 0:
                sell_qty = min(held_qty, abs(delta) / mark)
                if sell_qty * mark >= MIN_TRADE_USD:
                    self.place(sym, "sell", abs(delta), sell_qty)


def main() -> int:
    live = "--live" in sys.argv[1:]
    bot = Bot(live=live)
    log(f"Asep Equity Alpha bot live={live} symbols={','.join(bot.symbols)} gross_cap={GROSS_CAP:.0%}")
    while True:
        try:
            bot.run_cycle()
        except Exception as exc:
            log(f"cycle error: {exc}")
        if os.environ.get("ONCE") == "1" or not live:
            break
        time.sleep(max(60, int(os.environ.get("POLL_INTERVAL_SEC", "1800"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())