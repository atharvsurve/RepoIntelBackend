package com.booking;

public class BookingController {
    private final RefundPolicy refundPolicy;

    public BookingController(RefundPolicy refundPolicy) {
        this.refundPolicy = refundPolicy;
    }

    public int cancelReservation(String bookingId, int amountCents, int hoursBefore) {
        if (refundPolicy.isEligible(hoursBefore)) {
            return refundPolicy.computeRefundCents(amountCents, hoursBefore);
        }
        return 0;
    }

    public int cancelReservation(String bookingId, int amountCents) {
        return cancelReservation(bookingId, amountCents, 24);
    }
}
