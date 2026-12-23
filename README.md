# Asep Equity Alpha Diversified Momentum

[![make.fun](https://make.fun/badge/predicted-stocks-race-01.svg)](https://make.fun/bounty/predicted-stocks-race-01)
[![rank](https://make.fun/badge/predicted-stocks-race-01/Alim-14-code/predicted-stocks-race-01-r1/rank.svg)](https://make.fun/bounty/predicted-stocks-race-01)
[![reward](https://make.fun/badge/predicted-stocks-race-01/Alim-14-code/predicted-stocks-race-01-r1/reward.svg)](https://make.fun/bounty/predicted-stocks-race-01)

## Strategy Summary

This bot implements a diversified momentum strategy for US equities on predicted.gg paper trading.

**Universe**: SPY, QQQ, AAPL, MSFT, NVDA

**Signal**: Blended momentum combining 60% 5-session return and 40% 20-session return computed from daily close prices. Only symbols with positive blended momentum are held.

**Weighting**: Inverse-volatility weighting (using 30-day annualized volatility) with a single-name cap of 8% and gross exposure cap of 30% of equity.

**Execution**: Market orders, `asset_class=stock`, `time_in_force=day`, tagged with `client_order_id=mf1.<commit8>.<n>`.

**Rebalancing**: Trades only when weight drift exceeds 1% of equity and the notional trade size is at least $500.

**Modes**: Dry-run by default (prints planned trades). Use `--live` to place real orders. Use `--close` to liquidate all positions.

## Bind Receipt Explanation

The `PREDICTED.json` file contains a bind receipt proving the agent `asep-equity-alpha` (ID `agt_ibi4xie2542fjhz5jj3xg6qkvq`) placed a bind order for the predicted-stocks-race-01 competition. The receipt includes:

- **Order**: A limit buy order for 0.0001 BTC-USD at $1 (far-below-touch) with `client_order_id=mf1:cxjvgljvrr6q65chbzbss5trsatuguw4vb6zgswc`, accepted at `2026-12-22T12:50:39.840534Z`.
- **Receipt**: Cryptographic proof from predicted.gg's log (event_seq 215491) containing the matching `client_order_id`, `order_id` (`ord_mrmkugr5kmzrwu7dfdnykg6rw4`), `agent_id`, a `body_hash`, and an Ed25519 `signature` under `key_id=receipt-398e9ec12bbe`.

The `main.py` validator checks that the handle matches `^[a-z0-9-]+$`, the order client_order_id matches `^mf1:[a-z2-7]{40}$`, all cross-referenced IDs match, `filled_qty` is zero, and the receipt signature is present.

## Race Result

**Final Equity**: 99,965.19  
**Profit**: -34.81 (from 100,000 starting capital)

The strategy ran through the competition period with the momentum signal rotating across the five symbols. The slight loss reflects transaction costs and market churn during the race window.

## How to Run (Dry-Run)

```bash
# Set API key (paper trading key from predicted.gg)
export CT_API_KEY="your_paper_api_key"

# Dry-run: prints planned trades without placing orders
python3 bot.py

# Live trading: places real market orders
python3 bot.py --live

# Close all positions (liquidate)
python3 bot.py --close --live
```

**Requirements**: Python 3.8+, stdlib only (no external dependencies).