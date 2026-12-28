# Cash-First Crypto Desk — predicted-crypto-week-02

[![make.fun bounty](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/Bradestudio/predicted-crypto-week-02-cash-first/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/Bradestudio/predicted-crypto-week-02-cash-first/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

**Cash-First Crypto Desk: 7 perps long/short only when 1h EMA8/24 and
24h momentum agree, 0.12x gross cap vs 5x venue max, 3% max leg, -2%
leg stop, -0.30% daily brake, flat 6h before lock.**

A live paper-trading bot for the predicted.gg crypto race
(2026-12-28T21:54:00Z to 2027-01-04T21:54:00Z), scored by annualized
MPPM(gamma=10) with paid places requiring MPPM > 0 (beating cash par).
Gamma=10 charges roughly (gamma/2)*sigma^2 for variance, so the
default position is cash: a leg exists only while 1h trend and 24h
momentum agree by at least 1.0%. Disagreement is flat, not a smaller
bet. Gross exposure is hard-capped at 0.12x equity — one forty-second
of the venue's 5x — so a single liquidation (the scoring floor) would
need an impossible move on a 3% leg.

## Numbers

- 7 perps: BTC, ETH, SOL, XRP, NEAR, ZEC, HYPE (`<BASE>-PERP.HYPERLIQUID`),
  `asset_class: "crypto"` only, every race order tagged `mf1.<commit8>.<n>`
- Signal: 1h EMA8 vs EMA24 direction; trade only when 24h momentum
  agrees >= 1.0%, full size at >= 2.5% agreement, otherwise cash
- Sizing: 2.8% of equity strong / 1.6% base, inverse-vol scaled, 3%
  leg cap, 0.12x gross cap, 0.8% rebalance band, max 1
  rebalance/symbol/55min, every order far under the 25%-of-equity cap
- Risk: -2% per-leg stop (6h cooldown), half-trim at +4% leg profit,
  -0.30% UTC daily brake flattening the book, half size after -0.8%
  peak drawdown, no size increases in the final 24h, full flatten 6h
  before the lock
- Gates by construction: crypto perps only (out_of_class_fills = 0),
  a 1.5% probe leg from 2 Jan if fills are under 12 so
  window_fills >= 10 holds with margin

## Files

- `main.py` — sandbox entrypoint: copies `PREDICTED.json` to
  `/output/PREDICTED.json` byte-identically (stdlib only, offline)
- `bot.py` — the live bot (stdlib only; curl transport; config via
  `CT_API_KEY`, `COMMIT8`, `STATE_FILE` environment variables)
- `PREDICTED.json` — bind-by-receipt file linking this entry to its
  fresh predicted.gg agent
- `STRATEGY.md` — full strategy and risk rationale

No secrets are committed; the agent API key lives only in the launcher
environment on the entrant's machine.
