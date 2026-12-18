package com.turfmanagement.payment.client;

import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;

import com.turfmanagement.payment.dto.request.UpdateBookingStatusRequest;
import com.turfmanagement.payment.dto.response.BookingResponse;

@FeignClient(name = "BOOKING-SERVICE")
public interface BookingServiceClient {

    @GetMapping("/api/bookings/{id}")
    BookingResponse getBookingById(
            @PathVariable("id")
            Long bookingId,
            @RequestHeader("X-Customer-Id")
            Long customerId
    );

    @PutMapping(
            "/api/bookings/internal/{bookingId}/status"
    )
    void updateBookingStatus(
            @PathVariable("bookingId")
            Long bookingId,

            @RequestHeader("X-Customer-Id")
            Long customerId,
            @RequestBody
            UpdateBookingStatusRequest request
    );
}