package com.turfmanagement.turf_service.dto.response;

import com.turfmanagement.turf_service.enums.TurfStatus;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class TurfResponse {

    private Long id;

    private String name;
    private String location;
    private String sportType;
    private Double pricePerHour;
    private Long ownerId;
    private TurfStatus status;

    // getters setters
}
