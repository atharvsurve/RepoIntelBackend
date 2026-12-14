package com.booking;

public interface RefundPolicy {
    int computeRefundCents(int amountCents, int hoursBeforeDeparture);
    boolean isEligible(int hoursBeforeDeparture);
}
