package com.turfmanagement.booking_service.entity;
import java.time.Instant;
import java.time.LocalDate;

import com.turfmanagement.booking_service.enums.BookingStatus;

import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.Data;
import lombok.Getter;
import lombok.Setter;

@Entity
@Table(name = "bookings")
@Data
public class Booking {

    @Setter
    @Getter
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Getter
    @Setter
    private Long customerId;

    @Setter
    private Long turfId;

    private LocalDate bookingDate;

    private Double amount;

    @Enumerated(EnumType.STRING)
    private BookingStatus status;
    private Instant expiresAt;





}
