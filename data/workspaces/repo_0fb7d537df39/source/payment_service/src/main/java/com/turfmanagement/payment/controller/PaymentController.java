package com.turfmanagement.payment.controller;

import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import com.turfmanagement.payment.dto.request.CreatePaymentRequest;
import com.turfmanagement.payment.dto.request.VerifyPaymentRequest;
import com.turfmanagement.payment.dto.response.PaymentResponse;
import com.turfmanagement.payment.service.PaymentService;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;

@RestController
@RequestMapping("/api/payments")
@RequiredArgsConstructor
@SecurityRequirement(
        name = "Bearer Authentication"
)
public class PaymentController {

    private final PaymentService paymentService;


    @PostMapping
    public ResponseEntity<PaymentResponse> createPayment(
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long customerId,

            @Valid
            @RequestBody
            CreatePaymentRequest request) {

        PaymentResponse response =
                paymentService.createPayment(
                        customerId,
                        request
                );

        return ResponseEntity
                .status(HttpStatus.CREATED)
                .body(response);
    }

    @GetMapping("/{id}")
    public ResponseEntity<PaymentResponse> getPaymentById(
            @PathVariable Long id) {

        return ResponseEntity.ok(
                paymentService.getPaymentById(id));
    }
    @PostMapping("/verify")
    public ResponseEntity<PaymentResponse> verifyPayment(
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id") Long customerId,
            @Valid @RequestBody VerifyPaymentRequest request) {

        return ResponseEntity.ok(
                paymentService.verifyPayment(
                        customerId,
                        request
                )
        );
    }
    @GetMapping("/booking/{bookingId}")
    public ResponseEntity<PaymentResponse> getPaymentByBookingId(
            @PathVariable Long bookingId) {

        return ResponseEntity.ok(
                paymentService.getPaymentByBookingId(bookingId));
    }
}
