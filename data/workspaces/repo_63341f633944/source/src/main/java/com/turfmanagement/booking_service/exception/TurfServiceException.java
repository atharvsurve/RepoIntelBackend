package com.turfmanagement.booking_service.exception;

public class TurfServiceException
        extends RuntimeException {

    public TurfServiceException(
            String message) {

        super(message);
    }
}