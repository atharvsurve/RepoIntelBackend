# Booking Architecture

## Reservation Lifecycle
Bookings transition from `PENDING` to `CONFIRMED` after payment capture, and may move to `CANCELLED` within the configured cancellation window.

## Refund Rules
Full refunds apply when cancelled at least 24 hours before departure. Partial refunds apply inside 24 hours unless the fare is non-refundable.
