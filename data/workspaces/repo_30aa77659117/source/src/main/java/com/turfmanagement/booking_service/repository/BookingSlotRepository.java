package com.turfmanagement.booking_service.repository;

import java.time.LocalDate;
import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.turfmanagement.booking_service.entity.BookingSlot;

public interface BookingSlotRepository
        extends JpaRepository<BookingSlot, Long> {

    List<BookingSlot> findByBookingId(Long bookingId);

    boolean existsByTurfIdAndBookingDateAndSlotId(
            Long turfId,
            LocalDate bookingDate,
            Long slotId
    );


    void deleteByBookingId(Long bookingId);
}