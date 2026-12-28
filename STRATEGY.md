# Strategy — Cash-First Crypto Desk

## Why cash-first

Scoring is annualized MPPM(gamma=10) over 8 UTC calendar-day splits.
At gamma=10 the variance charge is about 5*sigma^2 per period: a book
with 1% daily volatility pays ~0.05%/day before it earns anything,
and paid places require MPPM > 0, i.e. beating holding cash. Most
entrants will run too much gross and pay the variance tax; a small
book that only exists when two independent trend measures agree keeps
sigma tiny while still collecting trend drift on the days it is on.

## Signal and sizing

- Universe: BTC, ETH, SOL, XRP, NEAR, ZEC, HYPE Hyperliquid perps on
  predicted.gg (`asset_class: "crypto"`), long or short.
- Direction: 1h EMA8 vs EMA24 (Coinbase spot candles as the signal
  feed; Hyperliquid info is unreachable from the entrant's network).
- Cash gate: no leg unless 24h momentum agrees with the EMA side by
  >= 1.0%; full size (2.8% of equity) at >= 2.5% agreement, base size
  (1.6%) between 1.0% and 2.5%, flat otherwise.
- Inverse-vol scaling by hourly log-return stdev vs the universe
  median; 3% hard leg cap; 0.12x hard gross cap (venue allows 5x;
  one order may open at most 25% of equity — ours are <= 3%).
- Rebalance band 0.8% of equity and at most one rebalance per symbol
  per 55 minutes: no churn, fees stay negligible.

## Risk guards (liquidation = scoring floor)

- Gross 0.12x and leg 3% make liquidation arithmetically remote:
  margin held per position dwarfs any plausible adverse move, and
  the -2% leg stop (6h cooldown) exits long before margin matters.
- Half-trim a leg at +4% unrealized; -0.30% UTC daily brake flattens
  everything and sits out the day; half size after a -0.8% drawdown
  from peak equity.
- Final 24h: trims/exits only, no size increases. Flatten fully 6h
  before the 2027-01-04T21:54:00Z lock so the last partial split is
  cash, not a coin flip.
- Fill gate: if window fills are under 12 on 2 Jan, hold the calmest
  leg at 1.5% in its trend direction so window_fills >= 10 holds.

## Integrity

Every race order carries client_order_id mf1.<commit8>.<n> with a
persisted monotonic counter (tagged share 100% by construction; the
mf1: bind order is excluded from orders_accepted by the venue).
Crypto perps only, so out_of_class_fills = 0. The sandbox entrypoint
main.py only copies PREDICTED.json to /output byte-identically; the
live bot runs on the entrant's machine with the API key in the
launcher environment, never committed.
