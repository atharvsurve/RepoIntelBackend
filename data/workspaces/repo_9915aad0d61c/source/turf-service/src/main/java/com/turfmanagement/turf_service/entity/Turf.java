package com.turfmanagement.turf_service.entity;

import com.turfmanagement.turf_service.enums.TurfStatus;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Entity
@Table(name="turfs")
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class Turf {

	@Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String name;

    private String location;

    private String sportType;

    private Double pricePerHour;

    private Long ownerId;

    @Enumerated(EnumType.STRING)
    private TurfStatus status;

}