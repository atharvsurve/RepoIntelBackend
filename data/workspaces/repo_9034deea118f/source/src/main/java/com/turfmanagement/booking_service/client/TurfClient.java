package com.turfmanagement.booking_service.client;


import com.turfmanagement.booking_service.dto.response.TurfSlotResponse;
import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;

import com.turfmanagement.booking_service.config.BookingFeignConfig;
import com.turfmanagement.booking_service.dto.response.TurfResponse;

@FeignClient(
        name = "TURF-SERVICE",
        configuration = BookingFeignConfig.class)
public interface TurfClient {

    @GetMapping("/api/turfs/{id}")
    TurfResponse getTurf(
            @PathVariable("id") Long id);

    @GetMapping("/api/turfs/slots/{slotId}")
    TurfSlotResponse getSlot(
            @PathVariable Long slotId);
}
