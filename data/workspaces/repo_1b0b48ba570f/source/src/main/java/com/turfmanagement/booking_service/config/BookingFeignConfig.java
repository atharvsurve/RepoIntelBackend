package com.turfmanagement.booking_service.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import feign.codec.ErrorDecoder;

@Configuration
public class BookingFeignConfig {

    @Bean
    public ErrorDecoder errorDecoder() {
        return new TurfServiceErrorDecoder();
    }
}
