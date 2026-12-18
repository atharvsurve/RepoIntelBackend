package com.turfmanagement.payment.service;

import com.turfmanagement.payment.dto.request.CreatePaymentRequest;
import com.turfmanagement.payment.dto.request.VerifyPaymentRequest;
import com.turfmanagement.payment.dto.response.PaymentResponse;
import org.springframework.transaction.annotation.Transactional;

public interface PaymentService {

    PaymentResponse createPayment(
            Long customerId,
            CreatePaymentRequest request
    );

    /*
     * Verifies payment using the signature received
     * from Razorpay Checkout.
     */
    @Transactional
    PaymentResponse verifyPayment(
            Long authenticatedCustomerId,
            VerifyPaymentRequest request);

    PaymentResponse getPaymentById(Long paymentId);

    PaymentResponse getPaymentByBookingId(Long bookingId);
}
