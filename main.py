#!/usr/bin/env python3
"""
Validate PREDICTED.json receipt and copy to output directory.
"""
import json
import os
import re
import shutil
import sys


def validate_predicted_json(data: dict) -> list[str]:
    """Validate PREDICTED.json structure. Returns list of error messages."""
    errors = []

    # Validate handle present and matches ^[a-z0-9-]+$
    handle = data.get("handle")
    if not handle:
        errors.append("missing handle")
    elif not isinstance(handle, str):
        errors.append("handle must be a string")
    elif not re.fullmatch(r"^[a-z0-9-]+$", handle):
        errors.append(f"handle does not match ^[a-z0-9-]+$: {handle}")

    # Validate order exists
    order = data.get("order")
    if not order:
        errors.append("missing order")
    elif not isinstance(order, dict):
        errors.append("order must be an object")

    # Validate receipt exists
    receipt = data.get("receipt")
    if not receipt:
        errors.append("missing receipt")
    elif not isinstance(receipt, dict):
        errors.append("receipt must be an object")

    if errors:
        return errors

    # Validate order.client_order_id matches regex ^mf1:[a-z2-7]{40}$
    client_order_id = order.get("client_order_id")
    if not client_order_id:
        errors.append("order.client_order_id missing")
    elif not isinstance(client_order_id, str):
        errors.append("order.client_order_id must be a string")
    elif not re.fullmatch(r"^mf1:[a-z2-7]{40}$", client_order_id):
        errors.append(f"order.client_order_id does not match ^mf1:[a-z2-7]{{40}}$: {client_order_id}")

    # Validate receipt fields match order
    # order uses 'id' for order_id, receipt uses 'order_id'
    if order.get("id") != receipt.get("order_id"):
        errors.append(f"receipt.order_id ({receipt.get('order_id')}) does not match order.id ({order.get('id')})")
    for field in ("client_order_id", "agent_id"):
        order_val = order.get(field)
        receipt_val = receipt.get(field)
        if order_val != receipt_val:
            errors.append(f"receipt.{field} ({receipt_val}) does not match order.{field} ({order_val})")

    # Validate order filled_qty is zero
    filled_qty = order.get("filled_qty")
    if filled_qty != "0" and filled_qty != 0:
        errors.append(f"order.filled_qty is not zero: {filled_qty}")

    # Validate receipt signature present
    signature = receipt.get("signature")
    if not signature:
        errors.append("receipt.signature missing")
    elif not isinstance(signature, str):
        errors.append("receipt.signature must be a string")

    return errors


def main() -> int:
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")

    input_path = os.path.join(bot_dir, "PREDICTED.json")
    output_path = os.path.join(output_dir, "PREDICTED.json")

    # Read PREDICTED.json
    try:
        with open(input_path, "r") as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"error: PREDICTED.json not found at {input_path}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON in {input_path}: {e}", file=sys.stderr)
        return 1

    # Validate
    errors = validate_predicted_json(data)
    if errors:
        for err in errors:
            print(f"validation error: {err}", file=sys.stderr)
        return 1

    # Create output directory
    os.makedirs(output_dir, exist_ok=True)

    # Copy file
    try:
        shutil.copy2(input_path, output_path)
    except OSError as e:
        print(f"error: failed to copy to {output_path}: {e}", file=sys.stderr)
        return 1

    print(f"copied {input_path} -> {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())