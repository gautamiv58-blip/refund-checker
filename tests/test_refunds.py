"""Tests for the Chai Corner Café refund SOP decision logic.

Covers every SOP rule and boundary as required by AGENTS.md.
All dates are explicit (no system clock).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from chai_corner.refunds import (
    MANAGER_APPROVAL_THRESHOLD,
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
    issue_manager_approved_refund,
)


def make_request(**overrides: object) -> RefundRequest:
    """Build a valid, approvable baseline request (overridable per test)."""
    base = {
        "purchase_date": date(2026, 12, 20),
        "refund_date": date(2026, 12, 22),
        "amount": Decimal("200"),
        "bill_shown": True,
        "is_opened": False,
        "payment_method": PaymentMethod.CASH,
    }
    base.update(overrides)
    return RefundRequest(**base)  # type: ignore[arg-type]


class TestRefundWindow:
    """SOP rule 1: refund allowed only within 7 days of purchase."""

    @pytest.mark.parametrize(
        ("days_after_purchase", "expected"),
        [
            (0, True),   # same day
            (1, True),
            (6, True),
            (7, True),   # boundary: day 7 allowed
            (8, False),  # boundary: day 8 rejected
            (30, False),
        ],
    )
    def test_window_boundaries(self, days_after_purchase: int, expected: bool) -> None:
        purchase = date(2026, 12, 1)
        refund = date(2026, 12, 1 + days_after_purchase) if days_after_purchase >= 0 else purchase
        # compute refund date safely by adding days
        from datetime import timedelta

        refund = purchase + timedelta(days=days_after_purchase)
        assert is_within_refund_window(purchase, refund) is expected

    def test_day_7_is_allowed(self) -> None:
        result = decide_refund(
            make_request(purchase_date=date(2026, 12, 1), refund_date=date(2026, 12, 8))
        )
        assert result.decision is RefundDecision.APPROVE

    def test_day_8_is_rejected(self) -> None:
        result = decide_refund(
            make_request(purchase_date=date(2026, 12, 1), refund_date=date(2026, 12, 9))
        )
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_WINDOW
        assert result.payout_method is None

    def test_refund_before_purchase_is_rejected(self) -> None:
        result = decide_refund(
            make_request(purchase_date=date(2026, 12, 10), refund_date=date(2026, 12, 9))
        )
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_WINDOW

    def test_same_day_is_allowed(self) -> None:
        result = decide_refund(
            make_request(purchase_date=date(2026, 12, 10), refund_date=date(2026, 12, 10))
        )
        assert result.decision is RefundDecision.APPROVE


class TestBillRequired:
    """SOP rule 2: customer must show the bill."""

    def test_bill_shown_allows_refund(self) -> None:
        result = decide_refund(make_request(bill_shown=True))
        assert result.decision is RefundDecision.APPROVE

    def test_no_bill_rejects(self) -> None:
        result = decide_refund(make_request(bill_shown=False))
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_BILL
        assert result.payout_method is None

    def test_no_bill_rejects_even_when_otherwise_eligible(self) -> None:
        # within window, not opened, small amount, upi
        result = decide_refund(
            make_request(bill_shown=False, amount=Decimal("100"), payment_method=PaymentMethod.UPI)
        )
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_BILL


class TestOpenedItems:
    """SOP rule 3: food or drink that has been opened gets no refund."""

    def test_unopened_allowed(self) -> None:
        result = decide_refund(make_request(is_opened=False))
        assert result.decision is RefundDecision.APPROVE

    def test_opened_rejected(self) -> None:
        result = decide_refund(make_request(is_opened=True))
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_OPENED
        assert result.payout_method is None

    def test_opened_rejected_even_if_within_7_days_bill_shown_small_amount(self) -> None:
        # Explicit case from AGENTS.md
        result = decide_refund(
            make_request(
                purchase_date=date(2026, 12, 20),
                refund_date=date(2026, 12, 21),
                bill_shown=True,
                is_opened=True,
                amount=Decimal("100"),
                payment_method=PaymentMethod.CASH,
            )
        )
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_OPENED

    def test_opened_drink_rejected(self) -> None:
        # SOP covers both food and drink; model uses is_opened for the item.
        result = decide_refund(make_request(is_opened=True, amount=Decimal("50")))
        assert result.decision is RefundDecision.REJECT


class TestManagerApprovalThreshold:
    """SOP rule 4: refunds above Rs. 500 need manager approval."""

    @pytest.mark.parametrize(
        ("amount", "expected_decision"),
        [
            (Decimal("0"), RefundDecision.APPROVE),
            (Decimal("1"), RefundDecision.APPROVE),
            (Decimal("499.99"), RefundDecision.APPROVE),
            (Decimal("500"), RefundDecision.APPROVE),       # boundary: exactly 500 approved
            (Decimal("500.01"), RefundDecision.ASK_MANAGER), # boundary: just above
            (Decimal("501"), RefundDecision.ASK_MANAGER),
            (Decimal("1000"), RefundDecision.ASK_MANAGER),
            (Decimal("99999"), RefundDecision.ASK_MANAGER),
        ],
    )
    def test_amount_thresholds(self, amount: Decimal, expected_decision: RefundDecision) -> None:
        result = decide_refund(make_request(amount=amount))
        assert result.decision is expected_decision

    def test_exactly_500_does_not_need_manager(self) -> None:
        result = decide_refund(make_request(amount=Decimal("500")))
        assert result.decision is RefundDecision.APPROVE
        assert result.reason == REASON_APPROVED

    def test_above_500_asks_manager(self) -> None:
        result = decide_refund(make_request(amount=Decimal("501")))
        assert result.decision is RefundDecision.ASK_MANAGER
        assert result.reason == REASON_MANAGER
        assert result.payout_method is not None  # payout method preserved for after approval

    def test_threshold_constant(self) -> None:
        assert MANAGER_APPROVAL_THRESHOLD == Decimal("500")


class TestRejectionPrecedence:
    """An ineligible request above Rs. 500 must REJECT, not ASK_MANAGER."""

    def test_old_purchase_over_500_rejects_not_ask_manager(self) -> None:
        result = decide_refund(
            make_request(
                purchase_date=date(2026, 12, 1),
                refund_date=date(2026, 12, 20),  # 19 days
                amount=Decimal("501"),
            )
        )
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_WINDOW

    def test_no_bill_over_500_rejects_not_ask_manager(self) -> None:
        result = decide_refund(make_request(bill_shown=False, amount=Decimal("1000")))
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_BILL

    def test_opened_over_500_rejects_not_ask_manager(self) -> None:
        result = decide_refund(make_request(is_opened=True, amount=Decimal("999")))
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_OPENED

    def test_before_purchase_over_500_rejects(self) -> None:
        result = decide_refund(
            make_request(
                purchase_date=date(2026, 12, 10),
                refund_date=date(2026, 12, 1),
                amount=Decimal("5000"),
            )
        )
        assert result.decision is RefundDecision.REJECT
        assert result.reason == REASON_WINDOW


class TestPayoutMethodPreservation:
    """Payout rule: refund paid back the same way the customer paid (cash or UPI)."""

    @pytest.mark.parametrize("method", [PaymentMethod.CASH, PaymentMethod.UPI])
    def test_approved_preserves_payment_method(self, method: PaymentMethod) -> None:
        result = decide_refund(make_request(amount=Decimal("200"), payment_method=method))
        assert result.decision is RefundDecision.APPROVE
        assert result.payout_method is method

    @pytest.mark.parametrize("method", [PaymentMethod.CASH, PaymentMethod.UPI])
    def test_manager_case_preserves_payment_method(self, method: PaymentMethod) -> None:
        result = decide_refund(make_request(amount=Decimal("600"), payment_method=method))
        assert result.decision is RefundDecision.ASK_MANAGER
        assert result.payout_method is method

    @pytest.mark.parametrize("method", [PaymentMethod.CASH, PaymentMethod.UPI])
    def test_manager_approved_issuance_preserves_payment_method(self, method: PaymentMethod) -> None:
        request = make_request(amount=Decimal("600"), payment_method=method)
        result = issue_manager_approved_refund(request)
        assert result.decision is RefundDecision.APPROVE
        assert result.payout_method is method

    def test_rejected_has_no_payout(self) -> None:
        result = decide_refund(make_request(bill_shown=False, payment_method=PaymentMethod.UPI))
        assert result.decision is RefundDecision.REJECT
        assert result.payout_method is None


class TestManagerApprovedIssuance:
    def test_cannot_issue_rejected_request(self) -> None:
        request = make_request(bill_shown=False, amount=Decimal("600"))
        with pytest.raises(ValueError, match="not eligible"):
            issue_manager_approved_refund(request)

    def test_issuing_already_approved_request_is_ok(self) -> None:
        request = make_request(amount=Decimal("100"), payment_method=PaymentMethod.UPI)
        result = issue_manager_approved_refund(request)
        assert result.decision is RefundDecision.APPROVE
        assert result.payout_method is PaymentMethod.UPI


class TestValidation:
    def test_negative_amount_rejected(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            make_request(amount=Decimal("-1"))

    def test_non_decimal_amount_rejected(self) -> None:
        with pytest.raises(TypeError, match="Decimal"):
            RefundRequest(
                purchase_date=date(2026, 12, 1),
                refund_date=date(2026, 12, 2),
                amount=100.0,  # type: ignore[arg-type]
                bill_shown=True,
                is_opened=False,
                payment_method=PaymentMethod.CASH,
            )

    def test_non_bool_bill_rejected(self) -> None:
        with pytest.raises(TypeError, match="bill_shown"):
            RefundRequest(
                purchase_date=date(2026, 12, 1),
                refund_date=date(2026, 12, 2),
                amount=Decimal("100"),
                bill_shown="yes",  # type: ignore[arg-type]
                is_opened=False,
                payment_method=PaymentMethod.CASH,
            )

    def test_non_payment_method_rejected(self) -> None:
        with pytest.raises(TypeError, match="payment_method"):
            RefundRequest(
                purchase_date=date(2026, 12, 1),
                refund_date=date(2026, 12, 2),
                amount=Decimal("100"),
                bill_shown=True,
                is_opened=False,
                payment_method="cash",  # type: ignore[arg-type]
            )

    def test_decide_refund_rejects_wrong_type(self) -> None:
        with pytest.raises(TypeError, match="RefundRequest"):
            decide_refund("not a request")  # type: ignore[arg-type]


class TestResultShape:
    def test_approved_result(self) -> None:
        result = decide_refund(make_request(amount=Decimal("100"), payment_method=PaymentMethod.CASH))
        assert result == RefundResult(RefundDecision.APPROVE, REASON_APPROVED, PaymentMethod.CASH)

    def test_manager_result(self) -> None:
        result = decide_refund(make_request(amount=Decimal("501"), payment_method=PaymentMethod.UPI))
        assert result == RefundResult(RefundDecision.ASK_MANAGER, REASON_MANAGER, PaymentMethod.UPI)

    def test_rejected_result_has_no_payout(self) -> None:
        result = decide_refund(make_request(bill_shown=False))
        assert result == RefundResult(RefundDecision.REJECT, REASON_BILL, None)
