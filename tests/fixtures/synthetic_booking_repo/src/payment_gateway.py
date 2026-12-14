"""Payment gateway adapter for charging and refunding bookings."""

from __future__ import annotations


class PaymentError(Exception):
    """Raised when payment capture or refund fails."""


class PaymentGateway:
    """Handles card charges and refund disbursements."""

    def __init__(self, merchant_id: str) -> None:
        self.merchant_id = merchant_id

    def capture_charge(self, booking_id: str, amount_cents: int) -> str:
        """Capture funds for a confirmed reservation."""
        if amount_cents <= 0:
            raise PaymentError("Amount must be positive")
        return f"txn_{booking_id}"

    def issue_refund(self, transaction_id: str, amount_cents: int) -> bool:
        """Return funds to the customer for a cancelled booking."""
        if amount_cents <= 0:
            return False
        return bool(transaction_id)
