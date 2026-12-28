"""Cash-First Crypto Desk - live bot for predicted-crypto-week-02.

Runs on the entrant's machine (never in the make.fun sandbox) against
the predicted.gg paper venue. MPPM(gamma=10) is dominated by the
variance penalty (gamma/2)*sigma^2 and paid places require beating
cash par (MPPM > 0), so this desk's default position is cash: it only
holds a leg when 1h EMA8/24 trend AND 24h momentum agree in sign and
the momentum is at least 1.0%; any disagreement is flat, not a smaller
bet. Book shape: 7 Hyperliquid crypto perps long/short, inverse-vol
sizing, 0.12x hard gross cap vs the 5x venue max (liquidation needs a
~40x adverse move on a 3% leg - effectively impossible), 3% max leg,
-2% leg stop with 6h cooldown, -0.30% UTC daily brake flattening the
book, half size after a -0.8% peak drawdown, no size increases in the
final 24h, full flatten 6h before the 2027-01-04T21:54:00Z lock.

Every race order is a market order on <BASE>-PERP.HYPERLIQUID with
asset_class "crypto" and client_order_id mf1.<commit8>.<n> (n
monotonic, persisted before sending so restarts never reuse a tag).
Only crypto perps are ordered: out_of_class_fills stays 0.

Config via environment (set by the launcher, never committed):
  CT_API_KEY   predicted.gg agent API key (required)
  COMMIT8      first 8 hex of the submitted commit (required)
  STATE_FILE   absolute path of the JSON state file (required)
  POLL_SECONDS tick interval, default 300
Transport is curl: urllib through this machine's egress proxy
truncates large responses (IncompleteRead), curl does not.
"""

import json
import math
import os
import subprocess
import time
from datetime import datetime, timezone

API = "https://api.predicted.gg"
BASES = ["BTC", "ETH", "SOL", "XRP", "NEAR", "ZEC", "HYPE"]
DEADLINE = datetime(2027, 1, 4, 21, 54, tzinfo=timezone.utc)
FLATTEN_AT = DEADLINE.timestamp() - 6 * 3600
NO_INCREASE_AT = DEADLINE.timestamp() - 24 * 3600

GROSS_CAP = 0.12        # fraction of equity, all legs combined
LEG_CAP = 0.03          # fraction of equity, single leg
STRONG = 0.028          # target leg, EMA+momentum agree >= 2.5%
BASE_FRAC = 0.016       # target leg, agree >= 1.0%
BAND = 0.008            # rebalance only if |target-current| > 0.8% eq
LEG_STOP = -0.02        # unrealized leg loss / leg notional
DAILY_BRAKE = -0.0030   # equity vs UTC day-start equity
PEAK_HALVE = -0.008     # drawdown from peak -> half size
MIN_ORDER_USD = 200.0   # dust guard; also <= 25% equity rule by far
QTY_STEP = {"BTC": 0.00001, "ETH": 0.0001, "SOL": 0.01, "XRP": 1.0,
            "NEAR": 0.1, "ZEC": 0.01, "HYPE": 0.01}
PROBE_AFTER = datetime(2027, 1, 2, tzinfo=timezone.utc).timestamp()
PROBE_FILLS = 12        # >=10 window-fills gate, with margin
BREADTH_MIN = 3         # legs need 3+ agreeing names behind them
REGIME_HOT = 0.006      # median hourly vol above this halves size
REGIME_CALM = 0.0025    # median hourly vol below this is calm tape

KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["COMMIT8"]
STATE_FILE = os.environ["STATE_FILE"]
POLL = int(os.environ.get("POLL_SECONDS", "300"))


def log(msg):
    print("[%s] %s" % (datetime.now(timezone.utc).isoformat(), msg),
          flush=True)


def http(method, url, body=None, auth=False):
    cmd = ["curl", "-s", "--max-time", "45", "-w", "\n%{http_code}",
           "-X", method, "-H", "Content-Type: application/json",
           "-H", "Accept: application/json",
           "-H", "User-Agent: cash-first-crypto-desk/1.0"]
    if auth:
        cmd += ["-H", "Authorization: Bearer " + KEY]
    if body is not None:
        cmd += ["-d", json.dumps(body)]
    cmd.append(url)
    last = None
    for attempt in range(4):
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=60)
            text = out.stdout.decode(errors="replace")
            payload, _, code = text.rpartition("\n")
            if code.strip().isdigit() and int(code) > 0:
                try:
                    return int(code), json.loads(payload or "{}")
                except ValueError:
                    return int(code), {"raw": payload[:300]}
            last = "empty response"
        except Exception as exc:  # retry, never crash the tick
            last = exc
        time.sleep(3 * (attempt + 1))
    log("http %s %s failed: %s" % (method, url, last))
    return 0, {}


def load_state():
    try:
        with open(STATE_FILE) as fh:
            return json.load(fh)
    except Exception:
        return {"seq": 0, "fills": 0, "peak": 100000.0, "day": None,
                "day_start": None, "brake_day": None, "cooldown": {},
                "last_trade": {}, "entry_px": {}}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, STATE_FILE)


def ema(values, span):
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def hourly_closes(base, hours=72):
    """1h closes from Coinbase Exchange public candles (no key).

    Hyperliquid's info endpoint is unreachable through this machine's
    egress proxy (empty responses); Coinbase spot candles for the
    same bases answer fast and track perp marks closely enough for
    an hourly EMA signal. Rows [time, low, high, open, close, vol],
    newest first.
    """
    url = ("https://api.exchange.coinbase.com/products/%s-USD/candles"
           "?granularity=3600" % base)
    status, doc = http("GET", url)
    if status != 200 or not isinstance(doc, list):
        return []
    rows = []
    for candle in doc:
        try:
            rows.append((int(candle[0]), float(candle[4])))
        except (IndexError, TypeError, ValueError):
            continue
    rows.sort()
    return [close for _, close in rows[-hours:]]


def signal(base):
    """(direction, strength, price, vol) or None.

    Cash-first gate: strength is 0 unless EMA8/24 trend and 24h
    momentum agree AND |momentum| >= 1.0%. Full size at >= 2.5%
    agreeing momentum. vol = stdev of hourly log returns, floored.
    """
    closes = hourly_closes(base)
    if len(closes) < 30:
        return None
    price = closes[-1]
    trend = 1 if ema(closes, 8) > ema(closes, 24) else -1
    mom24 = closes[-1] / closes[-25] - 1.0 if len(closes) >= 25 else 0.0
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(1, len(closes)) if closes[i - 1] > 0]
    mean = sum(rets) / len(rets)
    vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
    vol = max(vol, 0.002)
    agree = trend * mom24
    if agree >= 0.025:
        strength = 1.0
    elif agree >= 0.010:
        strength = 0.57
    else:
        strength = 0.0
    return trend, strength, price, vol


def breadth(signals):
    """Count names whose trend and momentum agree, per direction.

    A single coin spiking on its own headline is exactly the move a
    gamma=10 book should refuse: variance arrives before drift does.
    Requiring at least BREADTH_MIN agreeing names in a direction
    before any leg in that direction may open turns the desk from
    seven independent coin flips into one market-wide trend read.
    Returns (long_agree, short_agree) counts.
    """
    long_agree = 0
    short_agree = 0
    for trend, strength, _price, _vol in signals.values():
        if strength <= 0.0:
            continue
        if trend > 0:
            long_agree += 1
        else:
            short_agree += 1
    return long_agree, short_agree


def regime_scale(signals):
    """Volatility-regime size multiplier from median hourly vol.

    Calm tape (median hourly stdev under REGIME_CALM) earns full
    size; a hot tape (over REGIME_HOT, roughly 1.5% daily moves on
    the median name) halves every target before the gross cap even
    sees it, because the MPPM variance charge grows with sigma^2
    while trend drift does not. The middle band scales linearly
    between the two so size never jumps on one noisy print.
    """
    if not signals:
        return 0.0
    vols = sorted(sig[3] for sig in signals.values())
    median_vol = vols[len(vols) // 2]
    if median_vol <= REGIME_CALM:
        return 1.0
    if median_vol >= REGIME_HOT:
        return 0.5
    span = REGIME_HOT - REGIME_CALM
    return 1.0 - 0.5 * (median_vol - REGIME_CALM) / span


def describe_book(targets, equity):
    """One-line human summary of the target book for the tick log.

    Percentages of equity, signed, only non-zero legs, so a week of
    logs reads as the desk's diary: which side, how many names, how
    much gross. Cash-first means most lines should read mostly flat.
    """
    parts = []
    for base in BASES:
        frac = targets.get(base, 0.0) / equity if equity else 0.0
        if abs(frac) >= 0.0005:
            parts.append("%s%+.1f%%" % (base, frac * 100.0))
    gross = sum(abs(v) for v in targets.values()) / equity \
        if equity else 0.0
    return "book[%s] gross=%.3fx" % (" ".join(parts) or "cash", gross)


def account_equity():
    status, doc = http("GET", API + "/v1/account", auth=True)
    if status != 200:
        return None
    for domain in doc.get("domains", []):
        if domain.get("domain") == "crypto_perp":
            try:
                return float(domain["domain_equity"])
            except (KeyError, TypeError, ValueError):
                pass
    try:
        return float(doc["cash"])
    except (KeyError, TypeError, ValueError):
        return None


def positions():
    """Map base -> signed qty in coins, from GET /v1/positions."""
    status, doc = http("GET", API + "/v1/positions", auth=True)
    out = {}
    if status != 200:
        return out
    for item in doc.get("items", []):
        symbol = str(item.get("symbol", ""))
        if not symbol.endswith("-PERP.HYPERLIQUID"):
            continue
        base = symbol.split("-")[0]
        qty = None
        for field in ("qty", "quantity", "size", "position_qty",
                      "net_qty", "amount"):
            if item.get(field) is not None:
                try:
                    qty = float(item[field])
                    break
                except (TypeError, ValueError):
                    pass
        if qty is None:
            continue
        side = str(item.get("side", "")).lower()
        if side in ("short", "sell") and qty > 0:
            qty = -qty
        out[base] = out.get(base, 0.0) + qty
    return out


def place_order(state, base, side, qty_coins, why):
    """One tagged market order; tag counter persisted before sending
    so a crash can never reuse mf1.<commit8>.<n>."""
    step = QTY_STEP.get(base, 0.0001)
    qty_coins = math.floor(qty_coins / step) * step
    if qty_coins <= 0:
        return False
    state["seq"] += 1
    tag = "mf1.%s.%d" % (COMMIT8, state["seq"])
    save_state(state)
    body = {"client_order_id": tag,
            "symbol": base + "-PERP.HYPERLIQUID",
            "asset_class": "crypto",
            "side": side, "type": "market",
            "qty": ("%.8f" % qty_coins).rstrip("0").rstrip("."),
            "time_in_force": "gtc"}
    status, doc = http("POST", API + "/v1/orders", body, auth=True)
    order = doc.get("order", doc) if isinstance(doc, dict) else {}
    log("order %s %s %s qty=%s HTTP %s status=%s (%s)"
        % (tag, side, base, body["qty"], status,
           order.get("status"), why))
    if status in (200, 201, 202):
        state["fills"] += 1
        state["last_trade"][base] = time.time()
        save_state(state)
        return True
    log("order rejected body=%s" % json.dumps(doc)[:300])
    return False


def tick(state):
    now = time.time()
    equity = account_equity()
    if equity is None or equity <= 0:
        log("tick: no equity reading, skipping")
        return
    state["peak"] = max(state.get("peak", equity), equity)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if state.get("day") != today:
        state["day"] = today
        state["day_start"] = equity
    pos = positions()

    signals = {}
    for base in BASES:
        sig = signal(base)
        if sig:
            signals[base] = sig
    if not signals:
        log("tick equity=%.2f no signals" % equity)
        save_state(state)
        return

    brake = (state.get("brake_day") == today or
             (state.get("day_start") and
              equity / state["day_start"] - 1.0 <= DAILY_BRAKE))
    flatten = now >= FLATTEN_AT
    if brake and state.get("brake_day") != today:
        state["brake_day"] = today
        log("DAILY BRAKE hit equity=%.2f day_start=%.2f"
            % (equity, state["day_start"]))

    scale = 0.5 if equity / state["peak"] - 1.0 <= PEAK_HALVE else 1.0
    scale *= regime_scale(signals)
    long_agree, short_agree = breadth(signals)
    vols = {b: signals[b][3] for b in signals}
    med_vol = sorted(vols.values())[len(vols) // 2]

    targets = {}
    for base, (trend, strength, price, vol) in signals.items():
        if brake or flatten or strength == 0.0:
            targets[base] = 0.0
            continue
        if state.get("cooldown", {}).get(base, 0) > now:
            targets[base] = 0.0
            continue
        # Breadth gate: no lone-wolf legs. A direction needs at
        # least BREADTH_MIN agreeing names or it stays cash.
        agree = long_agree if trend > 0 else short_agree
        if agree < BREADTH_MIN:
            targets[base] = 0.0
            continue
        frac = (STRONG if strength >= 1.0 else BASE_FRAC)
        frac = frac * (med_vol / vol) * scale
        targets[base] = trend * min(frac, LEG_CAP) * equity

    gross = sum(abs(v) for v in targets.values())
    if gross > GROSS_CAP * equity:
        trim = GROSS_CAP * equity / gross
        targets = {b: v * trim for b, v in targets.items()}

    # Fill-count probe: from 2 Jan, if fills are short of the >=10
    # gate, hold the calmest leg at 1.5% in its trend direction.
    if (now >= PROBE_AFTER and state["fills"] < PROBE_FILLS
            and not brake and not flatten):
        calm = min(signals, key=lambda b: signals[b][3])
        if abs(targets.get(calm, 0.0)) < 0.015 * equity:
            targets[calm] = signals[calm][0] * 0.015 * equity
            log("probe: %s target 1.5%% (fills=%d)"
                % (calm, state["fills"]))

    for base in BASES:
        if base not in signals:
            continue
        price = signals[base][2]
        current_usd = pos.get(base, 0.0) * price
        target_usd = targets.get(base, 0.0)

        entry = state.get("entry_px", {}).get(base)
        if pos.get(base) and entry:
            leg_ret = (price / entry - 1.0) * (1 if pos[base] > 0
                                               else -1)
            if leg_ret <= LEG_STOP and target_usd != 0.0:
                log("LEG STOP %s ret=%.3f%% cooldown 6h"
                    % (base, leg_ret * 100))
                state.setdefault("cooldown", {})[base] = now + 6 * 3600
                target_usd = 0.0
            elif leg_ret >= 0.04 and abs(target_usd) > \
                    abs(current_usd) / 2:
                target_usd = current_usd / 2  # bank half of +4% leg

        delta = target_usd - current_usd
        if now >= NO_INCREASE_AT and not flatten:
            if abs(target_usd) > abs(current_usd):
                delta = 0.0  # final 24h: trim or exit only
        if abs(delta) < max(MIN_ORDER_USD, BAND * equity) \
                and target_usd != 0.0:
            continue
        if abs(delta) < MIN_ORDER_USD:
            continue
        last = state.get("last_trade", {}).get(base, 0)
        if target_usd != 0.0 and now - last < 55 * 60:
            continue  # max 1 rebalance/symbol/55min, exits exempt
        side = "buy" if delta > 0 else "sell"
        qty = abs(delta) / price
        if place_order(state, base, side, qty,
                       "target=%.0f current=%.0f"
                       % (target_usd, current_usd)):
            if target_usd == 0.0:
                state.get("entry_px", {}).pop(base, None)
            elif not pos.get(base) or \
                    (pos[base] > 0) != (target_usd > 0):
                state.setdefault("entry_px", {})[base] = price
            pos[base] = pos.get(base, 0.0) + (qty if side == "buy"
                                              else -qty)

    log("tick equity=%.2f peak=%.2f fills=%d seq=%d %s "
        "breadth=L%d/S%d brake=%s flatten=%s"
        % (equity, state["peak"], state["fills"], state["seq"],
           describe_book(targets, equity), long_agree, short_agree,
           bool(brake), flatten))
    save_state(state)


def selftest():
    """Offline checks of the pure helpers; no network, no orders.

    Run with `python3 bot.py --selftest` (dummy env is fine). Each
    check pins one rule the race depends on: the breadth gate counts
    only agreeing names, the regime scaler is monotone in vol and
    bounded in [0.5, 1.0], the book summary reports gross honestly,
    and the EMA of a rising series sits above its start. A failure
    raises instead of printing, so a broken edit cannot start live.
    """
    fake = {"BTC": (1, 1.0, 100.0, 0.002),
            "ETH": (1, 0.57, 50.0, 0.003),
            "SOL": (1, 1.0, 20.0, 0.004),
            "XRP": (-1, 0.0, 1.0, 0.005)}
    assert breadth(fake) == (3, 0), breadth(fake)
    calm = {b: (1, 1.0, 1.0, 0.002) for b in BASES}
    hot = {b: (1, 1.0, 1.0, 0.009) for b in BASES}
    assert regime_scale(calm) == 1.0
    assert regime_scale(hot) == 0.5
    mid = {b: (1, 1.0, 1.0, 0.00425) for b in BASES}
    assert 0.5 < regime_scale(mid) < 1.0
    assert regime_scale({}) == 0.0
    book = describe_book({"BTC": 3000.0, "ETH": -1500.0}, 100000.0)
    assert "BTC+3.0%" in book and "ETH-1.5%" in book, book
    assert "gross=0.045x" in book, book
    assert describe_book({}, 100000.0) == "book[cash] gross=0.000x"
    rising = [float(i) for i in range(1, 40)]
    assert ema(rising, 8) > ema(rising, 24) > rising[0]
    # Sizing invariants the venue and the scorer both care about:
    # one leg can never reach the 25%-of-equity single-order cap,
    # and the whole book can never reach even 1x, let alone 5x.
    assert LEG_CAP < 0.25 and GROSS_CAP < 1.0
    assert STRONG <= LEG_CAP and BASE_FRAC < STRONG
    assert DAILY_BRAKE < 0 < LEG_CAP and LEG_STOP < 0
    print("selftest OK: breadth, regime, book, ema, sizing caps")
    return 0


def main():
    if "--selftest" in os.sys.argv:
        return selftest()
    log("cash-first-crypto-desk start commit8=%s poll=%ds "
        "gross_cap=%.2f leg_cap=%.2f"
        % (COMMIT8, POLL, GROSS_CAP, LEG_CAP))
    state = load_state()
    while True:
        try:
            tick(state)
        except Exception as exc:
            log("tick error: %r" % (exc,))
        if time.time() > DEADLINE.timestamp() + 3600:
            log("past deadline +1h, exiting")
            return 0
        time.sleep(POLL)


if __name__ == "__main__":
    raise SystemExit(main())
