package com.turfmanagement.payment.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.LocalDateTime;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.turfmanagement.payment.dto.request.CreatePaymentRequest;
import com.turfmanagement.payment.dto.request.VerifyPaymentRequest;
import com.turfmanagement.payment.dto.response.PaymentResponse;
import com.turfmanagement.payment.enums.PaymentMethod;
import com.turfmanagement.payment.enums.PaymentStatus;
import com.turfmanagement.payment.service.PaymentService;

@WebMvcTest(PaymentController.class)
@AutoConfigureMockMvc(addFilters = false)
class PaymentControllerWebTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final Long PAYMENT_ID = 1L;
    private static final Long BOOKING_ID = 18L;

    private static final String RAZORPAY_ORDER_ID =
            "order_test_123";

    private static final String RAZORPAY_PAYMENT_ID =
            "pay_test_456";

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private PaymentService paymentService;

    @Nested
    @DisplayName("POST /api/payments")
    class CreatePaymentTests {

        @Test
        @DisplayName("should return 201 when payment request is valid")
        void shouldCreatePayment() throws Exception {

            when(
                    paymentService.createPayment(
                            eq(CUSTOMER_ID),
                            any(CreatePaymentRequest.class)
                    )
            ).thenReturn(
                    createPaymentResponse(
                            PaymentStatus.CREATED
                    )
            );

            mockMvc.perform(
                            post("/api/payments")
                                    .header(
                                            "X-Customer-Id",
                                            CUSTOMER_ID
                                    )
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content(
                                            """
                                            {
                                              "bookingId": 18
                                            }
                                            """
                                    )
                    )
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.id").value(1))
                    .andExpect(jsonPath("$.bookingId").value(18))
                    .andExpect(jsonPath("$.customerId").value(5))
                    .andExpect(jsonPath("$.amount").value(1800.0))
                    .andExpect(jsonPath("$.amountInPaise").value(180000))
                    .andExpect(jsonPath("$.currency").value("INR"))
                    .andExpect(
                            jsonPath("$.razorpayOrderId")
                                    .value(RAZORPAY_ORDER_ID)
                    )
                    .andExpect(jsonPath("$.status").value("CREATED"))
                    .andExpect(
                            jsonPath("$.paymentMethod")
                                    .value("RAZORPAY")
                    );

            verify(
                    paymentService
            ).createPayment(
                    eq(CUSTOMER_ID),
                    any(CreatePaymentRequest.class)
            );
        }

        @Test
        @DisplayName("should return 400 when booking ID is missing")
        void shouldRejectMissingBookingId() throws Exception {

            mockMvc.perform(
                            post("/api/payments")
                                    .header(
                                            "X-Customer-Id",
                                            CUSTOMER_ID
                                    )
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content("{}")
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).createPayment(
                    any(),
                    any()
            );
        }

        @Test
        @DisplayName("should return 400 when customer ID header is missing")
        void shouldRejectMissingCustomerHeader() throws Exception {

            mockMvc.perform(
                            post("/api/payments")
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content(
                                            """
                                            {
                                              "bookingId": 18
                                            }
                                            """
                                    )
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).createPayment(
                    any(),
                    any()
            );
        }

        @Test
        @DisplayName("should return 400 when request body is malformed JSON")
        void shouldRejectMalformedCreateJson() throws Exception {

            mockMvc.perform(
                            post("/api/payments")
                                    .header(
                                            "X-Customer-Id",
                                            CUSTOMER_ID
                                    )
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content(
                                            "{\"bookingId\":}"
                                    )
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).createPayment(
                    any(),
                    any()
            );
        }
    }

    @Nested
    @DisplayName("POST /api/payments/verify")
    class VerifyPaymentTests {

        @Test
        @DisplayName("should return 200 when verification request is valid")
        void shouldVerifyPayment() throws Exception {

            when(
                    paymentService.verifyPayment(
                            eq(CUSTOMER_ID),
                            any(VerifyPaymentRequest.class)
                    )
            ).thenReturn(
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    )
            );

            mockMvc.perform(
                            post("/api/payments/verify")
                                    .header(
                                            "X-Customer-Id",
                                            CUSTOMER_ID
                                    )
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content(validVerificationJson())
                    )
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.id").value(1))
                    .andExpect(jsonPath("$.bookingId").value(18))
                    .andExpect(jsonPath("$.customerId").value(5))
                    .andExpect(
                            jsonPath("$.razorpayOrderId")
                                    .value(RAZORPAY_ORDER_ID)
                    )
                    .andExpect(
                            jsonPath("$.razorpayPaymentId")
                                    .value(RAZORPAY_PAYMENT_ID)
                    )
                    .andExpect(jsonPath("$.status").value("SUCCESS"));

            verify(
                    paymentService
            ).verifyPayment(
                    eq(CUSTOMER_ID),
                    any(VerifyPaymentRequest.class)
            );
        }

        @Test
        @DisplayName("should return 400 when customer ID header is missing")
        void shouldRejectMissingCustomerHeader() throws Exception {

            mockMvc.perform(
                            post("/api/payments/verify")
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content(validVerificationJson())
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).verifyPayment(
                    any(),
                    any()
            );
        }

        @Test
        @DisplayName("should return 400 when verification JSON is malformed")
        void shouldRejectMalformedVerificationJson() throws Exception {

            mockMvc.perform(
                            post("/api/payments/verify")
                                    .header(
                                            "X-Customer-Id",
                                            CUSTOMER_ID
                                    )
                                    .contentType(
                                            MediaType.APPLICATION_JSON
                                    )
                                    .content(
                                            "{\"razorpayOrderId\":}"
                                    )
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).verifyPayment(
                    any(),
                    any()
            );
        }
    }

    @Nested
    @DisplayName("GET /api/payments/{id}")
    class GetPaymentByIdTests {

        @Test
        @DisplayName("should return payment by payment ID")
        void shouldGetPaymentById() throws Exception {

            when(
                    paymentService.getPaymentById(
                            PAYMENT_ID
                    )
            ).thenReturn(
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    )
            );

            mockMvc.perform(
                            get("/api/payments/1")
                    )
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.id").value(1))
                    .andExpect(jsonPath("$.bookingId").value(18))
                    .andExpect(jsonPath("$.status").value("SUCCESS"));

            verify(
                    paymentService
            ).getPaymentById(
                    PAYMENT_ID
            );
        }

        @Test
        @DisplayName("should return 400 when payment ID is not numeric")
        void shouldRejectNonNumericPaymentId() throws Exception {

            mockMvc.perform(
                            get("/api/payments/not-a-number")
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).getPaymentById(
                    any()
            );
        }
    }

    @Nested
    @DisplayName("GET /api/payments/booking/{bookingId}")
    class GetPaymentByBookingIdTests {

        @Test
        @DisplayName("should return payment by booking ID")
        void shouldGetPaymentByBookingId() throws Exception {

            when(
                    paymentService.getPaymentByBookingId(
                            BOOKING_ID
                    )
            ).thenReturn(
                    createPaymentResponse(
                            PaymentStatus.SUCCESS
                    )
            );

            mockMvc.perform(
                            get("/api/payments/booking/18")
                    )
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.id").value(1))
                    .andExpect(jsonPath("$.bookingId").value(18))
                    .andExpect(jsonPath("$.customerId").value(5));

            verify(
                    paymentService
            ).getPaymentByBookingId(
                    BOOKING_ID
            );
        }

        @Test
        @DisplayName("should return 400 when booking ID is not numeric")
        void shouldRejectNonNumericBookingId() throws Exception {

            mockMvc.perform(
                            get("/api/payments/booking/not-a-number")
                    )
                    .andExpect(status().isBadRequest());

            verify(
                    paymentService,
                    never()
            ).getPaymentByBookingId(
                    any()
            );
        }
    }

    private PaymentResponse createPaymentResponse(
            PaymentStatus status) {

        return PaymentResponse.builder()
                .id(PAYMENT_ID)
                .bookingId(BOOKING_ID)
                .customerId(CUSTOMER_ID)
                .amount(1800.0)
                .amountInPaise(180000L)
                .currency("INR")
                .razorpayKeyId("rzp_test_key")
                .razorpayOrderId(RAZORPAY_ORDER_ID)
                .razorpayPaymentId(
                        status == PaymentStatus.SUCCESS
                                ? RAZORPAY_PAYMENT_ID
                                : null
                )
                .status(status)
                .paymentMethod(PaymentMethod.RAZORPAY)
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

    private String validVerificationJson() {

        return """
                {
                  "razorpayOrderId": "order_test_123",
                  "razorpayPaymentId": "pay_test_456",
                  "razorpaySignature": "signature_test_789"
                }
                """;
    }
}
