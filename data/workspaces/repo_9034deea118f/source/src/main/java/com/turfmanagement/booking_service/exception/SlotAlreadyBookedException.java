package com.turfmanagement.booking_service.exception;

public class SlotAlreadyBookedException
        extends RuntimeException {

    public SlotAlreadyBookedException(
            String message) {

        super(message);
    }
}