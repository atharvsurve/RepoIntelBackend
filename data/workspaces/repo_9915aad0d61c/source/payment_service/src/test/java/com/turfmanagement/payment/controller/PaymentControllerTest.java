package com.turfmanagement.payment.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import com.turfmanagement.payment.dto.request.CreatePaymentRequest;
import com.turfmanagement.payment.dto.request.VerifyPaymentRequest;
import com.turfmanagement.payment.dto.response.PaymentResponse;
import com.turfmanagement.payment.enums.PaymentMethod;
import com.turfmanagement.payment.enums.PaymentStatus;
import com.turfmanagement.payment.service.PaymentService;

@ExtendWith(MockitoExtension.class)
class PaymentControllerTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final Long PAYMENT_ID = 1L;
    private static final Long BOOKING_ID = 18L;

    private static final String RAZORPAY_ORDER_ID =
            "order_test_123";

    private static final String RAZORPAY_PAYMENT_ID =
            "pay_test_456";

    private static final String RAZORPAY_SIGNATURE =
            "signature_test_789";

    @Mock
    private PaymentService paymentService;

    private PaymentController paymentController;

    @BeforeEach
    void setUp() {

        paymentController =
                new PaymentController(
                        paymentService
                );
    }

    @Nested
    @DisplayName("Create Payment")
    class CreatePaymentTests {

        @Test
        @DisplayName(
                "should return 201 when payment order is created"
        )
        void shouldCreatePayment() {

            // Arrange

            CreatePaymentRequest request =
                    createPaymentRequest();

            PaymentResponse expectedPayment =
                    createPaymentResponse(
                            PaymentStatus.CREATED
                    );

            when(
                    paymentService.createPayment(
                            CUSTOMER_ID,
                            request
                    )
            ).thenReturn(
                    expectedPayment
            );

            // Act

            ResponseEntity<PaymentResponse> response =
                    paymentController.createPayment(
                            CUSTOMER_ID,
                            request
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.CREATED
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody().getId()
            ).isEqualTo(
                    PAYMENT_ID
            );

            assertThat(
                    response.getBody().getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    response.getBody().getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    response.getBody().getAmount()
            ).isEqualTo(
                    1800.0
            );

            assertThat(
                    response.getBody().getAmountInPaise()
            ).isEqualTo(
                    180000L
            );

            assertThat(
                    response.getBody().getCurrency()
            ).isEqualTo(
                    "INR"
            );

            assertThat(
                    response.getBody().getStatus()
            ).isEqualTo(
                    PaymentStatus.CREATED
            );

            assertThat(
                    response.getBody().getPaymentMethod()
            ).isEqualTo(
                    PaymentMethod.RAZORPAY
            );

            assertThat(
                    response.getBody().getRazorpayOrderId()
            ).isEqualTo(
                    RAZORPAY_ORDER_ID
            );

            assertThat(
                    response.getBody().getRazorpayPaymentId()
            ).isNull();

            verify(
                    paymentService
            ).createPayment(
                    CUSTOMER_ID,
                    request
            );
        }

        @Test
        @DisplayName(
                "should pass customer ID and exact request to service"
        )
        void shouldPassExactCreateRequestToService() {

            // Arrange

            CreatePaymentRequest request =
                    createPaymentRequest();

            when(
                    paymentService.createPayment(
                            CUSTOMER_ID,
                            request
                    )
            ).thenReturn(
                    createPaymentResponse(
                            PaymentStatus.CREATED
                    )
            );

            // Act

            paymentController.createPayment(
                    CUSTOMER_ID,
                    request
            );

            // Assert

            verify(
                    paymentService
            ).createPayment(
                    CUSTOMER_ID,
                    request
            );
        }
    }

    @Nested
    @DisplayName("Verify Payment")
    class VerifyPaymentTests {

        @Test
        @DisplayName(
                "should return 200 when payment is verified"
        )
        void shouldVerifyPayment() {

            // Arrange

            VerifyPaymentRequest request =
                    createVerifyPaymentRequest();

            PaymentResponse expectedPayment =
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    );

            when(
                    paymentService.verifyPayment(
                            CUSTOMER_ID,
                            request
                    )
            ).thenReturn(
                    expectedPayment
            );

            // Act

            ResponseEntity<PaymentResponse> response =
                    paymentController.verifyPayment(
                            CUSTOMER_ID,
                            request
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody().getId()
            ).isEqualTo(
                    PAYMENT_ID
            );

            assertThat(
                    response.getBody().getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    response.getBody().getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    response.getBody().getStatus()
            ).isEqualTo(
                    PaymentStatus.SUCCESS
            );

            assertThat(
                    response.getBody().getRazorpayOrderId()
            ).isEqualTo(
                    RAZORPAY_ORDER_ID
            );

            assertThat(
                    response.getBody().getRazorpayPaymentId()
            ).isEqualTo(
                    RAZORPAY_PAYMENT_ID
            );

            verify(
                    paymentService
            ).verifyPayment(
                    CUSTOMER_ID,
                    request
            );
        }

        @Test
        @DisplayName(
                "should pass customer ID and exact verification request"
        )
        void shouldPassExactVerificationRequestToService() {

            // Arrange

            VerifyPaymentRequest request =
                    createVerifyPaymentRequest();

            when(
                    paymentService.verifyPayment(
                            CUSTOMER_ID,
                            request
                    )
            ).thenReturn(
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    )
            );

            // Act

            paymentController.verifyPayment(
                    CUSTOMER_ID,
                    request
            );

            // Assert

            verify(
                    paymentService
            ).verifyPayment(
                    CUSTOMER_ID,
                    request
            );
        }
    }

    @Nested
    @DisplayName("Get Payment By ID")
    class GetPaymentByIdTests {

        @Test
        @DisplayName(
                "should return 200 and payment when ID exists"
        )
        void shouldGetPaymentById() {

            // Arrange

            PaymentResponse expectedPayment =
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    );

            when(
                    paymentService.getPaymentById(
                            PAYMENT_ID
                    )
            ).thenReturn(
                    expectedPayment
            );

            // Act

            ResponseEntity<PaymentResponse> response =
                    paymentController.getPaymentById(
                            PAYMENT_ID
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody().getId()
            ).isEqualTo(
                    PAYMENT_ID
            );

            assertThat(
                    response.getBody().getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    response.getBody().getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    response.getBody().getStatus()
            ).isEqualTo(
                    PaymentStatus.SUCCESS
            );

            verify(
                    paymentService
            ).getPaymentById(
                    PAYMENT_ID
            );
        }
    }

    @Nested
    @DisplayName("Get Payment By Booking ID")
    class GetPaymentByBookingIdTests {

        @Test
        @DisplayName(
                "should return 200 and payment when booking ID exists"
        )
        void shouldGetPaymentByBookingId() {

            // Arrange

            PaymentResponse expectedPayment =
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    );

            when(
                    paymentService.getPaymentByBookingId(
                            BOOKING_ID
                    )
            ).thenReturn(
                    expectedPayment
            );

            // Act

            ResponseEntity<PaymentResponse> response =
                    paymentController
                            .getPaymentByBookingId(
                                    BOOKING_ID
                            );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody().getId()
            ).isEqualTo(
                    PAYMENT_ID
            );

            assertThat(
                    response.getBody().getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    response.getBody().getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    response.getBody().getStatus()
            ).isEqualTo(
                    PaymentStatus.SUCCESS
            );

            verify(
                    paymentService
            ).getPaymentByBookingId(
                    BOOKING_ID
            );
        }
    }

    private CreatePaymentRequest createPaymentRequest() {

        CreatePaymentRequest request =
                new CreatePaymentRequest();

        request.setBookingId(
                BOOKING_ID
        );

        return request;
    }

    private VerifyPaymentRequest createVerifyPaymentRequest() {

        VerifyPaymentRequest request =
                new VerifyPaymentRequest();

        request.setRazorpayOrderId(
                RAZORPAY_ORDER_ID
        );

        request.setRazorpayPaymentId(
                RAZORPAY_PAYMENT_ID
        );

        request.setRazorpaySignature(
                RAZORPAY_SIGNATURE
        );

        return request;
    }

    private PaymentResponse createPaymentResponse(
            PaymentStatus status) {

        return PaymentResponse.builder()
                .id(
                        PAYMENT_ID
                )
                .bookingId(
                        BOOKING_ID
                )
                .customerId(
                        CUSTOMER_ID
                )
                .amount(
                        1800.0
                )
                .amountInPaise(
                        180000L
                )
                .currency(
                        "INR"
                )
                .razorpayKeyId(
                        "rzp_test_key"
                )
                .razorpayOrderId(
                        RAZORPAY_ORDER_ID
                )
                .razorpayPaymentId(
                        status == PaymentStatus.SUCCESS
                                ? RAZORPAY_PAYMENT_ID
                                : null
                )
                .status(
                        status
                )
                .paymentMethod(
                        PaymentMethod.RAZORPAY
                )
                .createdAt(
                        LocalDateTime.of(
                                2026,
                                9,
                                15,
                                10,
                                30
                        )
                )
                .build();
    }
}