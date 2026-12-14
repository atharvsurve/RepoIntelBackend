"""Unit tests for BookingService creation and cancellation."""

from src.booking_service import BookingService
from src.notifications import NotificationDispatcher
from src.payment_gateway import PaymentGateway


def test_create_and_cancel_booking() -> None:
    svc = BookingService(PaymentGateway("m_1"), NotificationDispatcher())
    booking = svc.createBooking("bk_1", "usr_42", 10000, 2)
    assert booking.amount_cents == 10000
    refund = svc.cancel_booking("bk_1", hours_before_departure=48)
    assert refund == 10000
