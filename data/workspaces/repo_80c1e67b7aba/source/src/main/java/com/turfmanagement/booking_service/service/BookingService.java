package com.turfmanagement.booking_service.service;

import java.util.List;

import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.response.BookingResponse;
import com.turfmanagement.booking_service.enums.BookingStatus;

public interface BookingService {

    BookingResponse createBooking(
            Long customerId,
            CreateBookingRequest request);
    void updateBookingStatus(
            Long bookingId,
            Long customerId,
            BookingStatus newStatus
    );
    List<BookingResponse> getBookingsByTurf(
            Long turfId,
            Long ownerId,
            String role
    );
    public List<BookingResponse> getMyBookings(
            Long customerId);

    List<BookingResponse> getAllBookings();


    BookingResponse getBooking(Long bookingId, Long customerId);

    void cancelBooking(Long bookingId, Long customerId , String role);
}
