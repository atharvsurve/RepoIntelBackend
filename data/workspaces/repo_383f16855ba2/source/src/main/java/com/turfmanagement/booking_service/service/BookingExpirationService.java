package com.turfmanagement.booking_service.service;

import java.time.Instant;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.turfmanagement.booking_service.entity.Booking;
import com.turfmanagement.booking_service.enums.BookingStatus;
import com.turfmanagement.booking_service.repository.BookingRepository;
import com.turfmanagement.booking_service.repository.BookingSlotRepository;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

@Slf4j
@Service
@RequiredArgsConstructor
public class BookingExpirationService {

    private final BookingRepository bookingRepository;

    private final BookingSlotRepository
            bookingSlotRepository;

    @Transactional
    public int cancelExpiredBookings() {

        Instant currentTime =
                Instant.now();

        List<Booking> expiredBookings =
                bookingRepository
                        .findByStatusAndExpiresAtBefore(
                                BookingStatus.PENDING,
                                currentTime
                        );

        for (Booking booking : expiredBookings) {

            booking.setStatus(
                    BookingStatus.CANCELLED
            );

            bookingSlotRepository
                    .deleteByBookingId(
                            booking.getId()
                    );

            log.info(
                    "Expired booking cancelled and slots released, "
                            + "bookingId={}, expiredAt={}",
                    booking.getId(),
                    booking.getExpiresAt()
            );
        }

        /*
         * Explicit saveAll is optional for managed entities,
         * but it makes the intention clear.
         */
        bookingRepository.saveAll(
                expiredBookings
        );

        return expiredBookings.size();
    }
}
