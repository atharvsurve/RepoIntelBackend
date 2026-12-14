package com.turfmanagement.booking_service.repository;

import com.turfmanagement.booking_service.enums.BookingStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import com.turfmanagement.booking_service.entity.Booking;

import java.time.Instant;
import java.util.List;

@Repository
public interface BookingRepository
        extends JpaRepository<Booking, Long> {
    List<Booking> findByTurfId(
            Long turfId
    );

    List<Booking> findByCustomerId(
            Long customerId
    );

    List<Booking>
    findByStatusAndExpiresAtBefore(
            BookingStatus status,
            Instant currentTime

    );
}
