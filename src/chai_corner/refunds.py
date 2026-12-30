"""Refund decision logic for Chai Corner Café.

This module implements the SOP: "Standard Operating Procedure: Customer Refunds".
It is pure, deterministic, and has no I/O or clock reads.

SOP rules (source of truth):
1. A refund is allowed only within 7 days of purchase.
2. The customer must show the bill.
3. Food or drink that has been opened gets no refund.
4. Refunds above ₹500 need manager approval.

Payout rule: refunds are paid back the same way the customer paid (cash or UPI).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

# SOP constants
REFUND_WINDOW_DAYS = 7
MANAGER_APPROVAL_THRESHOLD = Decimal("500")

# Human-readable reason strings tied to SOP rules.
REASON_WINDOW = "Refund rejected: purchase is not within 7 days of the refund date (SOP rule 1)."
REASON_BILL = "Refund rejected: customer did not show the bill (SOP rule 2)."
REASON_OPENED = "Refund rejected: opened food or drink is not eligible for refund (SOP rule 3)."
REASON_MANAGER = "Manager approval required: refund amount is above Rs. 500 (SOP rule 4)."
REASON_APPROVED = "Refund approved: all SOP conditions are satisfied."


class PaymentMethod(Enum):
    """Original payment method. Payout must use the same method (SOP payout rule)."""

    CASH = "cash"
    UPI = "upi"


class RefundDecision(Enum):
    """Outcome of a refund evaluation."""

    APPROVE = "approve"
    ASK_MANAGER = "ask_manager"
    REJECT = "reject"


@dataclass(frozen=True)
class RefundRequest:
    """Input facts for a refund decision.

    All fields are required. Dates are explicit (no clock reads) and amount is
    a Decimal to avoid floating-point money errors.
    """

    purchase_date: date
    refund_date: date
    amount: Decimal
    bill_shown: bool
    is_opened: bool
    payment_method: PaymentMethod

    def __post_init__(self) -> None:
        if not isinstance(self.purchase_date, date) or isinstance(self.purchase_date, bool):
            raise TypeError("purchase_date must be a datetime.date")
        if not isinstance(self.refund_date, date) or isinstance(self.refund_date, bool):
            raise TypeError("refund_date must be a datetime.date")
        if not isinstance(self.amount, Decimal) or isinstance(self.amount, bool):
            raise TypeError("amount must be a Decimal")
        if not self.amount.is_finite():
            raise ValueError("amount must be a finite number")
        if self.amount < 0:
            raise ValueError("amount must not be negative")
        if not isinstance(self.bill_shown, bool):
            raise TypeError("bill_shown must be a bool")
        if not isinstance(self.is_opened, bool):
            raise TypeError("is_opened must be a bool")
        if not isinstance(self.payment_method, PaymentMethod):
            raise TypeError("payment_method must be a PaymentMethod")


@dataclass(frozen=True)
class RefundResult:
    """Decision plus reason and the payout method to use when applicable.

    ``payout_method`` is the original payment method for APPROVE/ASK_MANAGER
    outcomes (SOP payout rule). It is None for REJECT because no payout occurs.
    """

    decision: RefundDecision
    reason: str
    payout_method: PaymentMethod | None


def is_within_refund_window(purchase_date: date, refund_date: date) -> bool:
    """Return True when the refund is within 7 days of purchase (SOP rule 1).

    Boundary: 0 <= (refund_date - purchase_date).days <= 7 is allowed.
    Day 7 is allowed; day 8 is rejected. A refund dated before purchase is invalid.
    """
    days_since_purchase = (refund_date - purchase_date).days
    return 0 <= days_since_purchase <= REFUND_WINDOW_DAYS


def _validate_request(request: RefundRequest) -> None:
    if not isinstance(request, RefundRequest):
        raise TypeError("request must be a RefundRequest")


def decide_refund(request: RefundRequest) -> RefundResult:
    """Evaluate a refund request against the SOP and return a decision.

    Priority order is mandatory (per AGENTS.md/SOP):
      1. If any of rules 1-3 fails -> REJECT.
      2. If rules 1-3 pass and amount > 500 -> ASK_MANAGER.
      3. If rules 1-3 pass and amount <= 500 -> APPROVE.

    The system never auto-approves a refund above Rs. 500. When a manager
    approves an ASK_MANAGER case, the payout must use the original payment method.
    """
    _validate_request(request)

    # Rule 1: within 7 days of purchase.
    if not is_within_refund_window(request.purchase_date, request.refund_date):
        return RefundResult(RefundDecision.REJECT, REASON_WINDOW, None)

    # Rule 2: customer must show the bill.
    if not request.bill_shown:
        return RefundResult(RefundDecision.REJECT, REASON_BILL, None)

    # Rule 3: opened food or drink gets no refund.
    if request.is_opened:
        return RefundResult(RefundDecision.REJECT, REASON_OPENED, None)

    # Rule 4: above Rs. 500 needs manager approval. Exactly 500 is approved.
    if request.amount > MANAGER_APPROVAL_THRESHOLD:
        return RefundResult(
            RefundDecision.ASK_MANAGER,
            REASON_MANAGER,
            request.payment_method,
        )

    return RefundResult(RefundDecision.APPROVE, REASON_APPROVED, request.payment_method)


def issue_manager_approved_refund(request: RefundRequest) -> RefundResult:
    """Issue a refund after manager approval, preserving the original payout method.

    This is only valid for requests that evaluate to ASK_MANAGER. It re-checks
    the SOP rules to prevent accidental approval of an ineligible request.
    """
    result = decide_refund(request)
    if result.decision is RefundDecision.REJECT:
        raise ValueError(
            "Cannot issue refund: request is not eligible under SOP rules "
            f"({result.reason})"
        )
    if result.decision is RefundDecision.APPROVE:
        # Already approvable without manager; issuing is the same as approving.
        return result
    # ASK_MANAGER: manager has approved, so issue using original payment method.
    return RefundResult(
        RefundDecision.APPROVE,
        "Refund approved by manager: amount above Rs. 500 and all SOP conditions satisfied.",
        request.payment_method,
    )
