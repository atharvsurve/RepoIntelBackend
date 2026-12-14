package com.turfmanagement.booking_service.exception;

public class BookingAccessDeniedException
        extends RuntimeException {

    public BookingAccessDeniedException(String message) {
        super(message);
    }
}