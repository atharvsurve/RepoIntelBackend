package com.turfmanagement.booking_service.scheduler;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.turfmanagement.booking_service.service
        .BookingExpirationService;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

@Slf4j
@Component
@RequiredArgsConstructor
public class BookingExpirationScheduler {

    private final BookingExpirationService
            bookingExpirationService;

    @Scheduled(
            fixedDelayString =
                    "${booking.expiration-check-delay-ms:30000}"
    )
    public void cancelExpiredBookings() {

        int cancelledCount =
                bookingExpirationService
                        .cancelExpiredBookings();

        if (cancelledCount > 0) {
            log.info(
                    "Cancelled {} expired pending booking(s)",
                    cancelledCount
            );
        }
    }
}