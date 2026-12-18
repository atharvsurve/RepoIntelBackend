package com.turfmanagement.booking_service.exception;

public class BookingNotFoundException
        extends RuntimeException {

    public BookingNotFoundException(
            String message) {

        super(message);
    }
}
