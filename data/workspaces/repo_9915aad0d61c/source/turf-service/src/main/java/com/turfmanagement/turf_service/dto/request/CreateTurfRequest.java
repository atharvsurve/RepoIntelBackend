package com.turfmanagement.turf_service.dto.request;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import lombok.Data;

@Data
public class CreateTurfRequest {
	@NotBlank(message = "Turf name is required")
    private String name;
	@NotBlank(message = "Location is required")
    private String location;
	@NotBlank(message = "Sport type is required")
    private String sportType;

    @NotNull(message = "Price is required")
	@Positive(message = "Price must be greater than 0")
	private Double pricePerHour;

}
