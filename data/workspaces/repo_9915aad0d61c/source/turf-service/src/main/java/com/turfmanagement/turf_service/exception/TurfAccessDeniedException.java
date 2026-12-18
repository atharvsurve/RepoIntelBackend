package com.turfmanagement.turf_service.exception;

public class TurfAccessDeniedException
        extends RuntimeException {

    public TurfAccessDeniedException(
            String message) {

        super(message);
    }
}