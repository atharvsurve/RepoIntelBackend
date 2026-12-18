package com.turfmanagement.booking_service.dto.request;

import com.turfmanagement.booking_service.enums.BookingStatus;

import jakarta.validation.constraints.NotNull;
import lombok.Data;

@Data
public class UpdateBookingStatusRequest {

    @NotNull(message = "Booking status is required")
    private BookingStatus status;
}
