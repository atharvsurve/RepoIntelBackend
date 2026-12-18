package com.turfmanagement.turf_service.repository;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import jakarta.persistence.LockModeType;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.stereotype.Repository;

import com.turfmanagement.turf_service.entity.TurfSlot;

@Repository
public interface TurfSlotRepository
        extends JpaRepository<TurfSlot, Long> {

    /*
     * Checks whether a slot number is already generated
     * for the same turf and date.
     */
    boolean existsByTurfIdAndSlotDateAndSlotNumber(
            Long turfId,
            LocalDate slotDate,
            Integer slotNumber
    );

    /*
     * Gets one exact slot using:
     * turf ID + date + slot number.
     */
    Optional<TurfSlot> findByTurfIdAndSlotDateAndSlotNumber(
            Long turfId,
            LocalDate slotDate,
            Integer slotNumber
    );

    /*
     * Gets all slots, including unavailable slots,
     * for a turf and date.
     */
    List<TurfSlot> findByTurfIdAndSlotDateOrderBySlotNumberAsc(
            Long turfId,
            LocalDate slotDate
    );

    /*
     * Gets only available slots for a turf and date.
     */
    List<TurfSlot>
    findByTurfIdAndSlotDateAndAvailableTrueOrderBySlotNumberAsc(
            Long turfId,
            LocalDate slotDate
    );

    /*
     * Optional method for deleting all generated slots
     * for a turf and date.
     */
    void deleteByTurfIdAndSlotDate(
            Long turfId,
            LocalDate slotDate
    );
}