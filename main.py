"""Sandbox entrypoint for predicted-stocks-race-01 (Python 3.13, stdlib only).

The make.fun grading sandbox runs offline with env_secrets: false, so this
entrypoint does exactly one thing: validate the bind-by-receipt file and
copy PREDICTED.json from the repository root to /output/PREDICTED.json.
The live US equities momentum bot is bot.py and runs on the entrant's own
machine against https://api.predicted.gg; no keys ever enter this repo.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

NONCE_RE = re.compile(r"^mf1:[a-z2-7]{40}$")
HANDLE_RE = re.compile(r"^[a-z0-9-]{3,30}$")  # predicted.gg handle format


def validate(doc: dict) -> list[str]:
    """Return bind-file problems; empty means the receipt shape is sound."""
    problems: list[str] = []
    handle = doc.get("handle")
    if not handle:
        problems.append("handle missing")
    elif not HANDLE_RE.match(handle):
        problems.append("handle format invalid (lowercase alnum/hyphen, 3-30 chars)")
    order = doc.get("order") or {}
    receipt = doc.get("receipt") or {}
    nonce = str(order.get("client_order_id", ""))
    if not NONCE_RE.match(nonce):
        problems.append("order.client_order_id is not an mf1:<base32> nonce")
    if receipt.get("client_order_id") != nonce:
        problems.append("receipt client_order_id does not match the order")
    if receipt.get("order_id") != order.get("id"):
        problems.append("receipt order_id does not match the order id")
    if receipt.get("agent_id") != order.get("agent_id"):
        problems.append("receipt agent_id does not match the order")
    if order.get("filled_qty") not in ("0", "0.0", 0):
        problems.append("bind order must stay unfilled (far-below-touch)")
    if not receipt.get("signature"):
        problems.append("receipt signature missing")
    return problems


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    src = bot_dir / "PREDICTED.json"
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"PREDICTED.json unreadable in {bot_dir}: {exc}", file=sys.stderr)
        return 1
    problems = validate(doc)
    if problems:
        for problem in problems:
            print(f"invalid PREDICTED.json: {problem}", file=sys.stderr)
        return 1
    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, output_dir / "PREDICTED.json")
    print(f"copied PREDICTED.json for @{doc['handle']} to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())