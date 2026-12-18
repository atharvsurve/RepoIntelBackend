package com.turfmanagement.payment.dto.response;

import java.util.List;

import com.turfmanagement.payment.enums.BookingStatus;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class BookingResponse {

    private Long bookingId;

    private Long customerId;

    private Long turfId;

    private List<Long> slotIds;

    private Double amount;

    private BookingStatus status;
}