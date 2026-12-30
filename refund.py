"""Interactive refund checker for Chai Corner Cafe.

Run with::

    python refund.py

Questions are asked one at a time and stop as soon as an SOP rule fails.
Business decisions come from ``src/chai_corner/refunds.py``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TypeVar

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from chai_corner.refunds import (  # noqa: E402
    MANAGER_APPROVAL_THRESHOLD,
    REFUND_WINDOW_DAYS,
    REASON_APPROVED,
    REASON_BILL,
    REASON_MANAGER,
    REASON_OPENED,
    REASON_WINDOW,
    PaymentMethod,
    RefundDecision,
    RefundRequest,
    RefundResult,
    decide_refund,
    is_within_refund_window,
)

T = TypeVar("T")


def _prompt_until_valid(prompt: str, parse: Callable[[str], T]) -> T:
    """Ask until the answer parses, re-prompting with a clear error message."""
    while True:
        raw = input(prompt)
        try:
            return parse(raw.strip())
        except ValueError as exc:
            print(f"  Invalid input: {exc}")


def _parse_date(value: str) -> date:
    if len(value) != 10 or value[4] != "-" or value[7] != "-":
        raise ValueError("enter a date as YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("enter a real date as YYYY-MM-DD") from exc


def _parse_yes_no(value: str) -> bool:
    lowered = value.lower()
    if lowered in {"y", "yes"}:
        return True
    if lowered in {"n", "no"}:
        return False
    raise ValueError("answer y or n")


def _parse_amount(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("enter an amount in rupees, e.g. 250 or 500.50") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("enter a non-negative amount")
    return amount


def _parse_payment_method(value: str) -> PaymentMethod:
    lowered = value.lower()
    if lowered == "cash":
        return PaymentMethod.CASH
    if lowered == "upi":
        return PaymentMethod.UPI
    raise ValueError("enter cash or upi")


def show_result(result: RefundResult) -> None:
    """Print the decision, SOP reason, and payout method."""
    print(f"\nDecision: {result.decision.value.upper()}")
    print(f"Reason: {result.reason}")
    if result.decision is RefundDecision.REJECT:
        print("Payout: none")
        return
    payout = result.payout_method.value.upper() if result.payout_method else "UNKNOWN"
    if result.decision is RefundDecision.ASK_MANAGER:
        print("Do not issue the refund yet - get manager approval first.")
        print(f"Payout after approval: {payout} (same way the customer paid)")
    else:
        print(f"Payout: {payout} (same way the customer paid)")


def run_refund_check(today: date | None = None) -> RefundResult:
    """Ask the SOP questions one by one and return the resulting decision.

    ``today`` is the date used for the default refund date; pass it explicitly
    in tests so the CLI never depends on the system clock.
    """
    today = today if today is not None else date.today()

    print("Chai Corner Cafe - Customer Refund Check")
    print(
        f"SOP: within {REFUND_WINDOW_DAYS} days | bill required | opened items refused | "
        f"above Rs. {MANAGER_APPROVAL_THRESHOLD} needs manager approval"
    )

    purchase_date = _prompt_until_valid("\nPurchase date (YYYY-MM-DD): ", _parse_date)
    refund_date = _prompt_until_valid(
        f"Refund date (YYYY-MM-DD) [Enter = {today.isoformat()}]: ",
        lambda value: today if not value else _parse_date(value),
    )
    if not is_within_refund_window(purchase_date, refund_date):
        result = RefundResult(RefundDecision.REJECT, REASON_WINDOW, None)
        show_result(result)
        return result

    bill_shown = _prompt_until_valid("Was the bill shown? (y/n): ", _parse_yes_no)
    if not bill_shown:
        result = RefundResult(RefundDecision.REJECT, REASON_BILL, None)
        show_result(result)
        return result

    is_opened = _prompt_until_valid("Has the food or drink been opened? (y/n): ", _parse_yes_no)
    if is_opened:
        result = RefundResult(RefundDecision.REJECT, REASON_OPENED, None)
        show_result(result)
        return result

    amount = _prompt_until_valid("Refund amount (Rs.): ", _parse_amount)
    payment_method = _prompt_until_valid(
        "Original payment method (cash/upi): ", _parse_payment_method
    )

    result = decide_refund(
        RefundRequest(
            purchase_date=purchase_date,
            refund_date=refund_date,
            amount=amount,
            bill_shown=bill_shown,
            is_opened=is_opened,
            payment_method=payment_method,
        )
    )
    show_result(result)
    return result


def main(today: date | None = None) -> None:
    """Run the interactive checker, allowing multiple refund checks.

    ``today`` is forwarded to :func:`run_refund_check` for deterministic tests.
    """
    try:
        while True:
            print()
            run_refund_check(today=today)
            if not _prompt_until_valid("\nCheck another refund? (y/n): ", _parse_yes_no):
                break
    except (KeyboardInterrupt, EOFError):
        print("\nExited.")


if __name__ == "__main__":
    main()
