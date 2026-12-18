package com.turfmanagement.payment.dto.request;

import jakarta.validation.constraints.NotBlank;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class VerifyPaymentRequest {

    @NotBlank(
            message = "Razorpay order ID is required"
    )
    private String razorpayOrderId;

    @NotBlank(
            message = "Razorpay payment ID is required"
    )
    private String razorpayPaymentId;

    @NotBlank(
            message = "Razorpay signature is required"
    )
    private String razorpaySignature;
}