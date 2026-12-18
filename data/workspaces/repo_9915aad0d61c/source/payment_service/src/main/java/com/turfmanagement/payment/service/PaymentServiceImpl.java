package com.turfmanagement.payment.service;

import java.time.LocalDateTime;
import java.time.ZoneId;

import org.json.JSONObject;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.razorpay.Order;
import com.razorpay.RazorpayClient;
import com.razorpay.RazorpayException;
import com.razorpay.Utils;
import com.turfmanagement.payment.client.BookingServiceClient;
import com.turfmanagement.payment.dto.request.CreatePaymentRequest;
import com.turfmanagement.payment.dto.request.UpdateBookingStatusRequest;
import com.turfmanagement.payment.dto.request.VerifyPaymentRequest;
import com.turfmanagement.payment.dto.response.BookingResponse;
import com.turfmanagement.payment.dto.response.PaymentResponse;
import com.turfmanagement.payment.entity.Payment;
import com.turfmanagement.payment.enums.BookingStatus;
import com.turfmanagement.payment.enums.PaymentMethod;
import com.turfmanagement.payment.enums.PaymentStatus;
import com.turfmanagement.payment.exception.BookingNotFoundException;
import com.turfmanagement.payment.exception.DuplicatePaymentException;
import com.turfmanagement.payment.exception.PaymentAccessDeniedException;
import com.turfmanagement.payment.exception.RazorpayPaymentException;
import com.turfmanagement.payment.exception.ResourceNotFoundException;
import com.turfmanagement.payment.repository.PaymentRepository;

import feign.FeignException;
import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class PaymentServiceImpl
        implements PaymentService {

    private final PaymentRepository paymentRepository;

    private final BookingServiceClient bookingServiceClient;

    @Value("${razorpay.key.id}")
    private String keyId;

    @Value("${razorpay.key.secret}")
    private String keySecret;

    /*
     * Creates or returns a Razorpay order.
     *
     * This method does not confirm the booking.
     * Booking remains PENDING until payment verification succeeds.
     */
    @Override
    @Transactional
    public PaymentResponse createPayment(
            Long authenticatedCustomerId,
            CreatePaymentRequest request) {

        if (authenticatedCustomerId == null) {
            throw new PaymentAccessDeniedException(
                    "Authenticated customer ID is required"
            );
        }

        if (request == null
                || request.getBookingId() == null) {

            throw new IllegalArgumentException(
                    "Booking ID is required"
            );
        }

        Payment existingPayment =
                paymentRepository
                        .findByBookingId(
                                request.getBookingId()
                        )
                        .orElse(null);

        if (existingPayment != null) {

            if (!existingPayment.getCustomerId()
                    .equals(authenticatedCustomerId)) {

                throw new PaymentAccessDeniedException(
                        "You cannot access another customer's payment"
                );
            }

            /*
             * The booking is already paid.
             */
            if (existingPayment.getStatus()
                    == PaymentStatus.SUCCESS) {

                throw new DuplicatePaymentException(
                        "Payment is already completed for this booking"
                );
            }

            /*
             * Return the existing Razorpay order instead
             * of creating multiple orders.
             */
            if (existingPayment.getStatus()
                    == PaymentStatus.CREATED) {

                return mapToResponse(existingPayment);
            }

            /*
             * A fresh payment attempt is allowed after failure.
             */
            if (existingPayment.getStatus()
                    == PaymentStatus.FAILED) {

                paymentRepository.delete(existingPayment);
                paymentRepository.flush();
            }
        }

        try {

            /*
             * The trusted customer ID is forwarded to
             * Booking Service through Feign.
             */
            BookingResponse booking =
                    bookingServiceClient.getBookingById(
                            request.getBookingId(),

                            authenticatedCustomerId
                    );

            if (booking.getCustomerId() == null
                    || !booking.getCustomerId()
                    .equals(authenticatedCustomerId)) {

                throw new PaymentAccessDeniedException(
                        "You cannot pay for another customer's booking"
                );
            }

            if (booking.getStatus()
                    == BookingStatus.CANCELLED) {

                throw new RazorpayPaymentException(
                        "Cannot create payment for a cancelled booking"
                );
            }

            if (booking.getStatus()
                    == BookingStatus.CONFIRMED) {

                throw new DuplicatePaymentException(
                        "Booking is already confirmed"
                );
            }

            if (booking.getStatus()
                    != BookingStatus.PENDING) {

                throw new RazorpayPaymentException(
                        "Payment can only be created for a pending booking"
                );
            }

            if (booking.getAmount() == null
                    || booking.getAmount() <= 0) {

                throw new RazorpayPaymentException(
                        "Booking amount must be greater than zero"
                );
            }

            /*
             * Create the Razorpay order.
             */
            RazorpayClient razorpayClient =
                    new RazorpayClient(
                            keyId,
                            keySecret
                    );

            long amountInPaise =
                    Math.round(
                            booking.getAmount() * 100
                    );

            JSONObject orderRequest =
                    new JSONObject();

            orderRequest.put(
                    "amount",
                    amountInPaise
            );

            orderRequest.put(
                    "currency",
                    "INR"
            );

            orderRequest.put(
                    "receipt",
                    "booking_" + booking.getBookingId()
            );

            Order razorpayOrder =
                    razorpayClient.orders.create(
                            orderRequest
                    );

            String razorpayOrderId =
                    razorpayOrder.get("id");

            Payment payment =
                    Payment.builder()
                            .bookingId(
                                    booking.getBookingId()
                            )
                            .customerId(
                                    authenticatedCustomerId
                            )
                            .amount(
                                    booking.getAmount()
                            )
                            .paymentMethod(
                                    PaymentMethod.RAZORPAY
                            )
                            .status(
                                    PaymentStatus.CREATED
                            )
                            .razorpayOrderId(
                                    razorpayOrderId
                            )
                            .createdAt(
                                    LocalDateTime.now(ZoneId.of("Asia/Kolkata"))
                            )
                            .build();

            Payment savedPayment =
                    paymentRepository.save(payment);

            /*
             * Do not update the Booking status here.
             *
             * Booking remains PENDING until verifyPayment()
             * validates the Razorpay signature.
             */
            return mapToResponse(savedPayment);

        } catch (FeignException.NotFound exception) {

            throw new BookingNotFoundException(
                    "Booking not found with id: "
                            + request.getBookingId()
            );
        } catch (FeignException.Forbidden exception) {
            throw new PaymentAccessDeniedException(
                    "You cannot access this booking"
            );
        } catch (FeignException.Unauthorized exception) {

            throw new PaymentAccessDeniedException(
                    "Booking Service rejected the customer identity"
            );

        } catch (RazorpayException exception) {

            throw new RazorpayPaymentException(
                    "Failed to create Razorpay order: "
                            + exception.getMessage()
            );
        }
    }

    /*
     * Verifies payment using the signature received
     * from Razorpay Checkout.
     */
    @Transactional
    @Override
    public PaymentResponse verifyPayment(
            Long authenticatedCustomerId,
            VerifyPaymentRequest request) {

        if (authenticatedCustomerId == null) {
            throw new PaymentAccessDeniedException(
                    "Authenticated customer ID is required"
            );
        }

        if (request == null) {
            throw new IllegalArgumentException(
                    "Payment verification request is required"
            );
        }

        if (request.getRazorpayOrderId() == null
                || request.getRazorpayOrderId().isBlank()) {

            throw new IllegalArgumentException(
                    "Razorpay order ID is required"
            );
        }

        if (request.getRazorpayPaymentId() == null
                || request.getRazorpayPaymentId().isBlank()) {

            throw new IllegalArgumentException(
                    "Razorpay payment ID is required"
            );
        }

        if (request.getRazorpaySignature() == null
                || request.getRazorpaySignature().isBlank()) {

            throw new IllegalArgumentException(
                    "Razorpay signature is required"
            );
        }

        Payment payment =
                paymentRepository
                        .findByRazorpayOrderId(
                                request.getRazorpayOrderId()
                        )
                        .orElseThrow(() ->
                                new ResourceNotFoundException(
                                        "Payment not found for Razorpay order: "
                                                + request.getRazorpayOrderId()
                                )
                        );

        if (!payment.getCustomerId()
                .equals(authenticatedCustomerId)) {

            throw new PaymentAccessDeniedException(
                    "You cannot verify another customer's payment"
            );
        }

        /*
         * Allow repeated verification requests without
         * changing an already-successful payment.
         */
        if (payment.getStatus()
                == PaymentStatus.SUCCESS) {

            return mapToResponse(payment);
        }

        try {

            JSONObject verificationData =
                    new JSONObject();

            verificationData.put(
                    "razorpay_order_id",
                    request.getRazorpayOrderId()
            );

            verificationData.put(
                    "razorpay_payment_id",
                    request.getRazorpayPaymentId()
            );

            verificationData.put(
                    "razorpay_signature",
                    request.getRazorpaySignature()
            );

            boolean validSignature =
                    Utils.verifyPaymentSignature(
                            verificationData,
                            keySecret
                    );

            if (!validSignature) {

                payment.setStatus(
                        PaymentStatus.FAILED
                );

                Payment failedPayment =
                        paymentRepository.save(payment);

                /*
                 * Cancel the booking so its slots can
                 * become available again.
                 */
                bookingServiceClient.updateBookingStatus(
                        failedPayment.getBookingId(),
                        failedPayment.getCustomerId(),
                        new UpdateBookingStatusRequest(
                                "CANCELLED"
                        )
                );

                throw new RazorpayPaymentException(
                        "Invalid Razorpay payment signature"
                );
            }

            /*
             * Save payment success details.
             */
            payment.setStatus(
                    PaymentStatus.SUCCESS
            );

            payment.setRazorpayPaymentId(
                    request.getRazorpayPaymentId()
            );

            payment.setRazorpaySignature(
                    request.getRazorpaySignature()
            );

            Payment savedPayment =
                    paymentRepository.save(payment);

            /*
             * Confirm the booking only after successful
             * Razorpay signature verification.
             */
            bookingServiceClient.updateBookingStatus(
                    savedPayment.getBookingId(),
                    savedPayment.getCustomerId(),
                    new UpdateBookingStatusRequest(
                            "CONFIRMED"
                    )
            );

            return mapToResponse(savedPayment);

        } catch (RazorpayException exception) {

            throw new RazorpayPaymentException(
                    "Payment verification failed: "
                            + exception.getMessage()
            );

        } catch (FeignException exception) {

            throw new RazorpayPaymentException(
                    "Payment was processed, but booking status "
                            + "could not be updated: "
                            + exception.getMessage()
            );
        }
    }

    @Override
    public PaymentResponse getPaymentById(
            Long paymentId) {

        Payment payment =
                paymentRepository.findById(paymentId)
                        .orElseThrow(() ->
                                new ResourceNotFoundException(
                                        "Payment not found with id: "
                                                + paymentId
                                )
                        );

        return mapToResponse(payment);
    }

    @Override
    public PaymentResponse getPaymentByBookingId(
            Long bookingId) {

        Payment payment =
                paymentRepository
                        .findByBookingId(bookingId)
                        .orElseThrow(() ->
                                new ResourceNotFoundException(
                                        "Payment not found for booking: "
                                                + bookingId
                                )
                        );

        return mapToResponse(payment);
    }

    private PaymentResponse mapToResponse(
            Payment payment) {

        long amountInPaise =
                Math.round(
                        payment.getAmount() * 100
                );

        return PaymentResponse.builder()
                .id(payment.getId())
                .bookingId(payment.getBookingId())
                .customerId(payment.getCustomerId())
                .amount(payment.getAmount())
                .amountInPaise(amountInPaise)
                .currency("INR")
                .razorpayKeyId(keyId)
                .razorpayOrderId(
                        payment.getRazorpayOrderId()
                )
                .razorpayPaymentId(
                        payment.getRazorpayPaymentId()
                )
                .status(payment.getStatus())
                .paymentMethod(
                        payment.getPaymentMethod()
                )
                .createdAt(
                        payment.getCreatedAt()
                )
                .build();
    }
}