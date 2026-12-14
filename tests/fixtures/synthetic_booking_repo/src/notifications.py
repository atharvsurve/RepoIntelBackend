"""Email and webhook notifications for booking state changes."""

from __future__ import annotations


class NotificationDispatcher:
    """Sends confirmation and cancellation alerts to travelers."""

    def send_confirmation(self, user_id: str, booking_id: str) -> None:
        """Deliver booking confirmation notice."""
        _ = (user_id, booking_id)

    def send_cancellation(self, user_id: str, booking_id: str, refund_cents: int) -> None:
        """Deliver cancellation and refund summary."""
        _ = (user_id, booking_id, refund_cents)
