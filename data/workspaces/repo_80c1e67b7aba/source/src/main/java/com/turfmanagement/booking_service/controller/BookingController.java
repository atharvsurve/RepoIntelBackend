package com.turfmanagement.booking_service.controller;

import java.util.List;

import com.turfmanagement.booking_service.dto.request.UpdateBookingStatusRequest;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import org.springframework.security.core.Authentication;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.response.BookingResponse;
import com.turfmanagement.booking_service.service.BookingService;

import jakarta.validation.Valid;

@RestController
@RequestMapping("/api/bookings")
@SecurityRequirement(
        name = "Bearer Authentication"
)
public class BookingController {

    private final BookingService bookingService;

    public BookingController(
            BookingService bookingService) {

        this.bookingService = bookingService;
    }

    @PostMapping
    public ResponseEntity<BookingResponse> createBooking(
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id") Long customerId,
            @Valid @RequestBody CreateBookingRequest request) {

        BookingResponse response =
                bookingService.createBooking(
                        customerId,
                        request
                );

        return ResponseEntity
                .status(HttpStatus.CREATED)
                .body(response);
    }

    @GetMapping("/my")
    public ResponseEntity<List<BookingResponse>>
    getMyBookings(
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id") Long customerId) {

        return ResponseEntity.ok(
                bookingService.getMyBookings(customerId)
        );
    }

    @GetMapping("/turf/{turfId}")
    public ResponseEntity<List<BookingResponse>>
    getBookingsByTurf(
            @PathVariable("turfId")
            Long turfId,

            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long ownerId ,
            @Parameter(hidden = true)
            @RequestHeader("X-User-roles") String userRole
            ) {

        List<BookingResponse> bookings =
                bookingService.getBookingsByTurf(
                        turfId,
                        ownerId ,
                        userRole
                );

        return ResponseEntity.ok(bookings);
    }
    @GetMapping("/{id}")
    public ResponseEntity<BookingResponse> getBooking(

            @PathVariable("id") Long bookingId,
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id") Long customerId) {

        return ResponseEntity.ok(
                bookingService.getBooking(
                        bookingId,
                        customerId
                )
        );
    }

    @PutMapping("/{id}/cancel")
    public ResponseEntity<String> cancelBooking(
            @PathVariable("id") Long bookingId,
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id") Long customerId,
            @Parameter(hidden = true)
            @RequestHeader("X-User-Role") String role

    ) {


        bookingService.cancelBooking(
                bookingId,
                customerId,
                role
        );

        return ResponseEntity.ok(
                "Booking Cancelled Successfully"
        );
    }
    @PutMapping("/internal/{bookingId}/status")
    public ResponseEntity<String> updateBookingStatus(
            @PathVariable("bookingId") Long bookingId,
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id") Long customerId,
            @Valid @RequestBody
            UpdateBookingStatusRequest request) {

        bookingService.updateBookingStatus(
                bookingId,
                customerId,
                request.getStatus()
        );
        return ResponseEntity.ok(
                "Booking status updated successfully to "
                        + request.getStatus()
        );
    }

    @GetMapping("/admin/all")
    public ResponseEntity<List<BookingResponse>>
    getAllBookings() {

        return ResponseEntity.ok(
                bookingService.getAllBookings()
        );
    }


}