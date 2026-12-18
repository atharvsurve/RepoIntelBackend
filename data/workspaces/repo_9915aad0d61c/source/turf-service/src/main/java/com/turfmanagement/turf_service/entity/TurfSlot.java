package com.turfmanagement.turf_service.entity;

import java.time.LocalDate;
import java.time.LocalTime;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.UniqueConstraint;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Entity
@Table(
		name = "turf_slots",
		uniqueConstraints = {
				@UniqueConstraint(
						name = "uk_turf_date_slot_number",
						columnNames = {
								"turf_id",
								"slot_date",
								"slot_number"
						}
				)
		}
)
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class TurfSlot {

	/*
	 * Database primary key.
	 *
	 * This value is globally unique, but it is not
	 * the reusable slot number from 1 to 24.
	 */
	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	/*
	 * Turf to which this slot belongs.
	 */
	@Column(
			name = "turf_id",
			nullable = false
	)
	private Long turfId;

	/*
	 * Date on which this slot is available.
	 */
	@Column(
			name = "slot_date",
			nullable = false
	)
	private LocalDate slotDate;

	/*
	 * Reusable slot number from 1 to 24.
	 *
	 * Example:
	 * Slot 1  = 00:00 to 01:00
	 * Slot 8  = 07:00 to 08:00
	 * Slot 24 = 23:00 to 00:00
	 */
	@Column(name = "slot_number", nullable = false)
	private Integer slotNumber;

	@Column(
			name = "start_time",
			nullable = false
	)
	private LocalTime startTime;

	@Column(
			name = "end_time",
			nullable = false
	)
	private LocalTime endTime;

	@Column(
			name = "available",
			nullable = false
	)
	private Boolean available;

}