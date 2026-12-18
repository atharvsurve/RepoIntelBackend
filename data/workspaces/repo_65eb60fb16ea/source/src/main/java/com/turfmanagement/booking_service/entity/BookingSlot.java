package com.turfmanagement.booking_service.entity;

import java.time.LocalDate;

import jakarta.persistence.*;
import lombok.AllArgsConstructor;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

@Entity
@Table(
        name = "booking_slots",
        uniqueConstraints = {
                @UniqueConstraint(
                        name = "uk_turf_date_slot",
                        columnNames = {
                                "turf_id",
                                "booking_date",
                                "slot_id"
                        }
                )
        }
)
@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
public class BookingSlot {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(
            name = "booking_id",
            nullable = false
    )
    private Long bookingId;

    @Column(
            name = "turf_id",
            nullable = false
    )
    private Long turfId;

    @Column(
            name = "booking_date",
            nullable = false
    )
    private LocalDate bookingDate;

    @Column(
            name = "slot_id",
            nullable = false
    )
    private Long slotId;
}