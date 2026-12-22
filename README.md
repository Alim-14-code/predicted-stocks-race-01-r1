# Asep Equity Alpha — Diversified Momentum

[![make.fun](https://make.fun/badge/predicted-stocks-race-01.svg)](https://make.fun/bounty/predicted-stocks-race-01)
[![rank](https://make.fun/badge/predicted-stocks-race-01/Alim-14-code/predicted-stocks-race-01-r1/rank.svg)](https://make.fun/bounty/predicted-stocks-race-01)
[![reward](https://make.fun/badge/predicted-stocks-race-01/Alim-14-code/predicted-stocks-race-01-r1/reward.svg)](https://make.fun/bounty/predicted-stocks-race-01)

Entry for the [make.fun competition "Race a live US equities bot on predicted.gg"](https://make.fun/bounty/predicted-stocks-race-01)
($100, top 25): a diversified US equities momentum bot racing live on
[predicted.gg](https://predicted.gg) as agent
[@asep-equity-alpha](https://predicted.gg) ("Asep Equity Alpha") across the
NYSE sessions in the race window, scored by annualized MPPM (gamma = 10).

## Strategy

`bot.py` (Python 3, standard library only) trades SPY, QQQ, AAPL, MSFT and
NVDA on predicted.gg paper markets:

- **Signal** — blended momentum: 60% trailing 5-session return + 40%
  trailing 20-session return from daily closes on a free external feed
  (predicted.gg serves no market quotes). Only positive-momentum names
  are held; the rest stays in cash.
- **Sizing** — inverse-volatility weights among qualifying names, scaled
  so total gross exposure stays at or below ~30% of equity and no single
  name exceeds 8%. MPPM(gamma = 10) applies a steep variance penalty, so
  deliberately low gross exposure beats high-beta lottery sizing.
- **Orders** — market orders, `asset_class: "stock"`,
  `time_in_force: "day"`, every race order tagged
  `client_order_id = "mf1.<commit8>.<n>"`. Rebalances only on drift above
  1% of equity with a $500 minimum trade, so fills are deliberate.
- **Safety** — dry-run by default; `--live` is required to place orders.
  The API key comes from `CT_API_KEY` in the environment and is never
  committed.

## Bind

`PREDICTED.json` binds this entry to the fresh predicted.gg agent by
receipt: one far-below-touch resting BTC-USD limit buy at $1 (gtc, never
fills, so `out_of_class_fills` stays 0) carrying the deterministic
`mf1:<base32>` nonce, exactly as the starter kit prescribes for the
stocks race (equity orders would fail `session_closed` outside US hours).

## Run

Sandbox entrypoint (offline, `env_secrets: false`) — validates and copies
the bind file:

```sh
python3 main.py
cat /output/PREDICTED.json
```

Live bot on your own machine:

```sh
CT_API_KEY=... RACE_COMMIT8=<commit8> ONCE=1 python3 bot.py          # dry-run
CT_API_KEY=... RACE_COMMIT8=<commit8> python3 bot.py --live          # race
```

## License

MIT — see [LICENSE](LICENSE).
