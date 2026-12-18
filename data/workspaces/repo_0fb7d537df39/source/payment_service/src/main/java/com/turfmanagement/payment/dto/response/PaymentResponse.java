package com.turfmanagement.payment.dto.response;

import com.turfmanagement.payment.enums.PaymentMethod;
import com.turfmanagement.payment.enums.PaymentStatus;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class PaymentResponse {

    private Long id;
    private Long bookingId;
    private Long customerId;
    private Double amount;

    private Long amountInPaise;
    private String currency;
    private String razorpayKeyId;

    private String razorpayOrderId;
    private String razorpayPaymentId;
    private PaymentStatus status;
    private PaymentMethod paymentMethod;
    private LocalDateTime createdAt;
}
