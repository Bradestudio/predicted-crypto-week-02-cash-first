"""Cash-First Crypto Desk - sandbox entrypoint, predicted-crypto-week-02.

The make.fun sandbox is network-isolated; nothing printed here is scored.
This program's single job is copying the bind-by-receipt file
PREDICTED.json from the repository root (/bot in the sandbox) to
/output/PREDICTED.json, byte-identically across both grading runs.
The live bot is bot.py, run on the entrant's own machine against
predicted.gg; it is never executed in the sandbox and no secret is
read anywhere in this file.

Strategy in one paragraph (full detail in STRATEGY.md): 7 Hyperliquid
crypto perps (BTC/ETH/SOL/XRP/NEAR/ZEC/HYPE) traded long/short ONLY
when 1h EMA8/24 trend and 24h momentum agree - disagreement means
cash, not a smaller bet. Gross exposure is hard-capped at 0.12x equity
against a 5x venue limit because MPPM(gamma=10) charges about
(gamma/2)*sigma^2 for variance: calm beats courage. Max leg 3% of
equity, -2% leg stop, -0.30% UTC daily brake, full flatten 6h before
the 2027-01-04T21:54:00Z lock so the final split is cash.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "PREDICTED.json")
OUTPUT_DIR = "/output"
OUTPUT = os.path.join(OUTPUT_DIR, "PREDICTED.json")
BIND_CAP_BYTES = 16384


def load_bind(path):
    """Return raw bind-file bytes after a sanity check.

    The grader re-verifies the signed receipt itself; here we refuse
    to copy anything obviously not a bind file (bad JSON, no handle,
    no receipt signature, nonce not mf1:<40 chars>) so a broken repo
    fails loudly in local testing instead of silently at intake.
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    if len(raw) > BIND_CAP_BYTES:
        raise ValueError("PREDICTED.json over the 16384-byte bind cap")
    doc = json.loads(raw.decode("utf-8"))
    handle = doc.get("handle")
    order = doc.get("order") or {}
    receipt = doc.get("receipt") or {}
    nonce = order.get("client_order_id") or ""
    if not handle:
        raise ValueError("PREDICTED.json has no handle")
    if not receipt.get("signature"):
        raise ValueError("PREDICTED.json receipt has no signature")
    if len(nonce) != 44 or not nonce.startswith("mf1:"):
        raise ValueError("bind nonce is not mf1:<40 chars>: %r" % nonce)
    return raw


def main():
    raw = load_bind(SOURCE)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    # Exact source bytes, no re-serialization: both grading runs must
    # produce byte-identical /output/PREDICTED.json. Read back and
    # compare so a short write cannot pass unnoticed.
    with open(OUTPUT, "wb") as fh:
        fh.write(raw)
    with open(OUTPUT, "rb") as fh:
        copied = fh.read()
    if copied != raw:
        raise IOError("copied PREDICTED.json differs from source")
    print("PREDICTED.json copied: %d bytes" % len(raw))
    return 0


if __name__ == "__main__":
    sys.exit(main())
