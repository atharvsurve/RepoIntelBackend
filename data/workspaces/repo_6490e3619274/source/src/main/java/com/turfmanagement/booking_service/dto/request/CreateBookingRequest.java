package com.turfmanagement.booking_service.dto.request;

import java.time.LocalDate;
import java.util.List;

import jakarta.validation.constraints.FutureOrPresent;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import lombok.Data;

@Data
public class CreateBookingRequest {
    @NotNull(message = "Turf ID is required")
    private Long turfId;

    @NotNull(message = "Booking date is required")
    @FutureOrPresent(
            message = "Booking date cannot be in the past"
    )
    private LocalDate bookingDate;

    @NotEmpty(
            message = "At least one slot is required"
    )
    private List<Long> slotIds;
}