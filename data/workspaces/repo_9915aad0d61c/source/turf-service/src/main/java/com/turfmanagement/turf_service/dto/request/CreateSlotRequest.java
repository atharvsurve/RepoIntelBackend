package com.turfmanagement.turf_service.dto.request;
import java.time.LocalDate;
import java.time.LocalTime;

import jakarta.validation.constraints.NotNull;
import lombok.Data;

@Data
public class CreateSlotRequest {
	@NotNull(message = "Slot date is required")
    private LocalDate slotDate;
	@NotNull(message = "Start time is required")
    private LocalTime startTime;
	@NotNull(message = "End time is required")
    private LocalTime endTime;
    private Integer slotNumber;

}