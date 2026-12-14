"""Booking service orchestrating creation, cancellation, and refund logic."""

from __future__ import annotations

from .models import Booking, BookingStatus
from .notifications import NotificationDispatcher
from .payment_gateway import PaymentGateway
from .validators import validate_seat_count, validate_user_token


class RefundCalculator:
    """Computes refund amounts based on cancellation policy."""

    def is_refundable(self, booking: Booking, hours_before_departure: int) -> bool:
        """Check whether a booking qualifies for a refund."""
        return booking.refundable and hours_before_departure >= 24

    def calculate_refund_cents(self, booking: Booking, hours_before_departure: int) -> int:
        """Return the refund amount in cents for a cancelled booking."""
        if not booking.refundable:
            return 0
        if hours_before_departure >= 24:
            return booking.amount_cents
        return booking.amount_cents // 2


class BookingService:
    """Coordinates reservation creation and cancellation workflows."""

    def __init__(
        self,
        gateway: PaymentGateway,
        notifier: NotificationDispatcher,
    ) -> None:
        self.gateway = gateway
        self.notifier = notifier
        self.refund_calculator = RefundCalculator()
        self._bookings: dict[str, Booking] = {}

    def createBooking(self, booking_id: str, user_id: str, amount_cents: int, seats: int) -> Booking:
        """Validate input, charge payment, store booking, and notify the customer."""
        if not validate_user_token(user_id):
            raise ValueError("Invalid user token")
        if not validate_seat_count(seats):
            raise ValueError("Invalid seat count")

        self.gateway.capture_charge(booking_id, amount_cents)
        booking = Booking(
            booking_id=booking_id,
            user_id=user_id,
            amount_cents=amount_cents,
            status=BookingStatus.CONFIRMED,
        )
        self._bookings[booking_id] = booking
        self.notifier.send_confirmation(user_id, booking_id)
        return booking

    def cancel_booking(self, booking_id: str, hours_before_departure: int) -> int:
        """Cancel a reservation, issue any eligible refund, and dispatch alert."""
        booking = self._bookings[booking_id]
        booking.status = BookingStatus.CANCELLED
        refund = self.refund_calculator.calculate_refund_cents(booking, hours_before_departure)
        if refund > 0:
            self.gateway.issue_refund(f"txn_{booking_id}", refund)
        self.notifier.send_cancellation(booking.user_id, booking_id, refund)
        return refund
