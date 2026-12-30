# AGENTS.md — Chai Corner Café Refund System (Python)

## Project overview

This is a **Python** project that implements the customer refund decision process for
**Chai Corner Café**. The sole business specification is the SOP PDF:

`C:\Users\ASUS\Downloads\Cafe refund SOP.pdf` — *"Standard Operating Procedure: Customer Refunds"*.

Purpose (from the SOP): *"This SOP tells staff when a customer gets a refund."*
When implementing or changing behaviour, treat the SOP as the source of truth. Do not
invent extra policies, exceptions, or approval tiers.

## Business rules (from the SOP)

1. A refund is allowed only **within 7 days of purchase**.
2. The customer **must show the bill**.
3. **Food or drink that has been opened gets no refund**.
4. Refunds **above ₹500** need **manager approval**.

Payout rule: **Refunds are paid back the same way the customer paid (cash or UPI).**
Never change the payout method (e.g., no cash instead of UPI, no store credit).

## Decision logic (priority order is mandatory)

Evaluate rules 1–3 first, then the amount check:

| Step | Condition | Result |
| --- | --- | --- |
| 1 | Any of rules 1–3 fails (older than 7 days, no bill, or item opened) | `REJECT` |
| 2 | Rules 1–3 all pass **and** amount is strictly greater than ₹500 | `ASK_MANAGER` |
| 3 | Rules 1–3 all pass **and** amount is ₹500 or less | `APPROVE` |

`ASK_MANAGER` is **not** an approval: the system must never auto-approve a refund
above ₹500. Once a manager approves, issue the refund using the original payment
method (cash or UPI).

### Boundary interpretations

- "Within 7 days" means `0 <= (refund_date - purchase_date).days <= 7`; day 7 is
  allowed, day 8 is rejected. A refund dated before the purchase is invalid/rejected.
- "Above ₹500" means **strictly** `amount > 500`; exactly ₹500 is approved without
  manager approval.
- The bill requirement is a boolean fact ("bill shown" / "bill not shown") — the SOP
  defines no bill format, number, or verification rules.
- "Opened" covers both food and drink; any opened item means no refund.
- The SOP defines no partial refunds, quantity-based checks, or loyalty exceptions.
  Do not add them.

## Expected Python project layout

Keep the project small, pure-Python, and testable:

```
AGENTS.md
pyproject.toml
src/
    chai_corner/
        __init__.py
        refunds.py       # domain model + decision function
tests/
    test_refunds.py      # pytest test suite
```

- Target **Python 3.10+**, standard library only for runtime code; `pytest` for tests.
- Expose a pure, deterministic decision function (no I/O, no global state, no clock
  reads inside the business logic — pass dates in). Suggested shape:

```python
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

class PaymentMethod(Enum):
    CASH = "cash"
    UPI = "upi"

class RefundDecision(Enum):
    APPROVE = "approve"
    ASK_MANAGER = "ask_manager"
    REJECT = "reject"

@dataclass(frozen=True)
class RefundRequest:
    purchase_date: date
    refund_date: date
    amount: Decimal          # INR; never use float for money
    bill_shown: bool
    is_opened: bool
    payment_method: PaymentMethod
```

- Return the decision (and, when approved after manager sign-off, the original
  `payment_method`) without mutating the request.

## Coding standards

- Use type hints on all functions and dataclasses; use `Decimal` (or integer paise)
  for currency, never `float`.
- Use `date`/`datetime` from the standard library for all date arithmetic; reject
  invalid date ordering explicitly.
- Keep rule evaluation in one clearly named function so the precedence in the table
  above is obvious and easy to audit.
- Add short docstrings that reference the SOP rule numbers.
- Format and lint with `ruff` (or `black` + `flake8`) if configured; keep code free of
  external runtime dependencies.
- Do not hard-code staff names, bill IDs, or store-specific constants not present in
  the SOP.

## Testing requirements

- Use `pytest` with table-driven/parametrized tests covering **every** branch and
  boundary:
  - Days 0, 7 (allowed) and 8 (rejected); refund before purchase (rejected).
  - Bill shown vs. not shown (with all other rules passing).
  - Opened food and opened drink (rejected even if within 7 days, bill shown, and
    amount ≤ ₹500).
  - Amounts ₹0, ₹500 (approve), ₹500.01 / ₹501 (ask manager), and large amounts.
  - Rejection precedence: an ineligible request above ₹500 must `REJECT`, not
    `ASK_MANAGER`.
  - Payout method preservation for `cash` and `upi` (including manager-approved
    cases).
- Tests must not rely on the system clock; always pass explicit dates.
- Verify `pytest` passes before declaring a task complete.

## Agent workflow

1. Read the SOP PDF above before changing any refund behaviour.
2. Implement only rules stated in the SOP; ask the user if a requirement is ambiguous
   rather than guessing a new policy.
3. Update tests for every rule or boundary change, then run `pytest`.
4. Keep this file in sync whenever the SOP or project conventions change.
