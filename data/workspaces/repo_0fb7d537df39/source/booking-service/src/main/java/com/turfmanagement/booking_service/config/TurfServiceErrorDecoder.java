package com.turfmanagement.booking_service.config;

import com.turfmanagement.booking_service.exception.TurfServiceException;

import feign.Response;
import feign.codec.ErrorDecoder;

public class TurfServiceErrorDecoder
        implements ErrorDecoder {

    @Override
    public Exception decode(
            String methodKey,
            Response response) {

        if (response.status() == 404) {

            return new TurfServiceException(
                    "Turf not found");
        }

        return new Exception(
                "Turf Service unavailable");
    }
}