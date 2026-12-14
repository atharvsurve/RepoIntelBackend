package com.turfmanagement.booking_service.dto.response;

import lombok.Data;

import java.time.LocalDate;
import java.time.LocalTime;

@Data
public class TurfSlotResponse {

    private Long id;

    private LocalDate slotDate;

    private LocalTime startTime;

    private LocalTime endTime;

    private Boolean available;

    private Long turfId;
}