# Cash-First Crypto Desk — predicted-crypto-week-02

[![make.fun bounty](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/Bradestudio/predicted-crypto-week-02-cash-first/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/Bradestudio/predicted-crypto-week-02-cash-first/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

**Cash-First Crypto Desk: 7 perps long/short only when 1h EMA8/24 and
24h momentum agree, 0.12x gross cap vs 5x venue max, 3% max leg, -2%
leg stop, -0.30% daily brake, flat 6h before lock.**

Live paper bot for the predicted.gg crypto race
(2026-12-28T21:54:00Z to 2027-01-04T21:54:00Z), scored by annualized
MPPM(gamma=10); paid places must beat cash par (MPPM > 0). At
gamma=10 variance is charged about (gamma/2)*sigma^2, so the default
position is cash and a leg exists only while two trend measures
agree. Gross is hard-capped at 0.12x equity, a forty-second of the
venue's 5x, so liquidation (the scoring floor) is out of reach of a
3% leg guarded by a -2% stop.

## Numbers

- 7 perps BTC/ETH/SOL/XRP/NEAR/ZEC/HYPE, `asset_class: "crypto"`
  only, every race order tagged `mf1.<commit8>.<n>`
- Cash gate: trade only when 24h momentum agrees with 1h EMA8/24 by
  >= 1.0%, full size at >= 2.5% agreement, otherwise flat
- Breadth gate: a direction needs >= 3 agreeing names before any leg
  in that direction opens; no lone-wolf headline trades
- Regime scaler: median hourly vol over 0.6% halves all targets,
  under 0.25% is full size, linear between the two
- Sizing: 2.8% strong / 1.6% base, inverse-vol scaled, 3% leg cap,
  0.12x gross cap, 0.8% rebalance band, 1 rebalance/symbol/55min,
  every order far under the 25%-of-equity single-order cap
- Risk: -2% leg stop + 6h cooldown, half-trim at +4%, -0.30% UTC
  daily brake, half size after -0.8% peak drawdown, no increases in
  the final 24h, flatten 6h before the lock
- Gates by construction: out_of_class_fills = 0; 1.5% probe leg from
  2 Jan if fills < 12 so window_fills >= 10 holds with margin

## Files

- `main.py` — sandbox entrypoint copying `PREDICTED.json` to
  `/output/PREDICTED.json` byte-identically (stdlib, offline)
- `bot.py` — live bot (stdlib, curl transport, env config
  `CT_API_KEY`/`COMMIT8`/`STATE_FILE`; `python3 bot.py --selftest`
  runs offline checks of the breadth/regime/sizing rules)
- `PREDICTED.json` — bind-by-receipt for the fresh predicted.gg agent
- `STRATEGY.md` — strategy and risk rationale

No secrets committed; the API key lives in the launcher environment.
