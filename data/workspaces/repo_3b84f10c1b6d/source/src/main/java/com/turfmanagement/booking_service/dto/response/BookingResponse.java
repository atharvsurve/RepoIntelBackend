package com.turfmanagement.booking_service.dto.response;

import com.turfmanagement.booking_service.enums.BookingStatus;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDate;
import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class BookingResponse {

    private Long bookingId;

    private Long customerId;

    private Long turfId;

    private List<Long> slotIds;

    private Double amount;

    private BookingStatus status;

    private LocalDate bookingDate;


}
