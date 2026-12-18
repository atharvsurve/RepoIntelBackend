package com.turfmanagement.payment.repository;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.LocalDateTime;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;

import com.turfmanagement.payment.entity.Payment;
import com.turfmanagement.payment.enums.PaymentMethod;
import com.turfmanagement.payment.enums.PaymentStatus;

@DataJpaTest
class PaymentRepositoryTest {

    @Autowired
    private PaymentRepository paymentRepository;

    private static final Long BOOKING_ID = 18L;

    private static final Long CUSTOMER_ID = 5L;

    private static final String RAZORPAY_ORDER_ID =
            "order_test_123";

    private Payment payment;

    @BeforeEach
    void setUp() {

        payment =
                Payment.builder()
                        .bookingId(
                                BOOKING_ID
                        )
                        .customerId(
                                CUSTOMER_ID
                        )
                        .amount(
                                1800.0
                        )
                        .paymentMethod(
                                PaymentMethod.RAZORPAY
                        )
                        .status(
                                PaymentStatus.CREATED
                        )
                        .razorpayOrderId(
                                RAZORPAY_ORDER_ID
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

    @Nested
    @DisplayName("Save Payment")
    class SavePaymentTests {

        @Test
        @DisplayName(
                "should save payment successfully"
        )
        void shouldSavePayment() {

            // Arrange
            // Payment object is prepared in setUp().

            // Act

            Payment savedPayment =
                    paymentRepository.saveAndFlush(
                            payment
                    );

            // Assert

            assertThat(
                    savedPayment
            ).isNotNull();

            assertThat(
                    savedPayment.getId()
            ).isNotNull();

            assertThat(
                    savedPayment.getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    savedPayment.getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    savedPayment.getAmount()
            ).isEqualTo(
                    1800.0
            );

            assertThat(
                    savedPayment.getPaymentMethod()
            ).isEqualTo(
                    PaymentMethod.RAZORPAY
            );

            assertThat(
                    savedPayment.getStatus()
            ).isEqualTo(
                    PaymentStatus.CREATED
            );

            assertThat(
                    savedPayment.getRazorpayOrderId()
            ).isEqualTo(
                    RAZORPAY_ORDER_ID
            );

            assertThat(
                    savedPayment.getCreatedAt()
            ).isEqualTo(
                    LocalDateTime.of(
                            2026,
                            9,
                            15,
                            10,
                            30
                    )
            );
        }
    }

    @Nested
    @DisplayName("Find Payment By ID")
    class FindPaymentByIdTests {

        @Test
        @DisplayName(
                "should return payment when payment ID exists"
        )
        void shouldFindPaymentById() {

            // Arrange

            Payment savedPayment =
                    paymentRepository.saveAndFlush(
                            payment
                    );

            Long paymentId =
                    savedPayment.getId();

            // Act

            Optional<Payment> result =
                    paymentRepository.findById(
                            paymentId
                    );

            // Assert

            assertThat(
                    result
            ).isPresent();

            Payment foundPayment =
                    result.get();

            assertThat(
                    foundPayment.getId()
            ).isEqualTo(
                    paymentId
            );

            assertThat(
                    foundPayment.getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    foundPayment.getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    foundPayment.getStatus()
            ).isEqualTo(
                    PaymentStatus.CREATED
            );
        }

        @Test
        @DisplayName(
                "should return empty when payment ID does not exist"
        )
        void shouldReturnEmptyWhenPaymentIdDoesNotExist() {

            // Act

            Optional<Payment> result =
                    paymentRepository.findById(
                            999999L
                    );

            // Assert

            assertThat(
                    result
            ).isEmpty();
        }
    }

    @Nested
    @DisplayName("Find Payment By Booking ID")
    class FindPaymentByBookingIdTests {

        @Test
        @DisplayName(
                "should return payment when booking ID exists"
        )
        void shouldFindPaymentByBookingId() {

            // Arrange

            paymentRepository.saveAndFlush(
                    payment
            );

            // Act

            Optional<Payment> result =
                    paymentRepository.findByBookingId(
                            BOOKING_ID
                    );

            // Assert

            assertThat(
                    result
            ).isPresent();

            Payment foundPayment =
                    result.get();

            assertThat(
                    foundPayment.getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    foundPayment.getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );

            assertThat(
                    foundPayment.getAmount()
            ).isEqualTo(
                    1800.0
            );

            assertThat(
                    foundPayment.getStatus()
            ).isEqualTo(
                    PaymentStatus.CREATED
            );

            assertThat(
                    foundPayment.getRazorpayOrderId()
            ).isEqualTo(
                    RAZORPAY_ORDER_ID
            );
        }

        @Test
        @DisplayName(
                "should return empty when booking ID does not exist"
        )
        void shouldReturnEmptyWhenBookingIdDoesNotExist() {

            // Arrange

            paymentRepository.saveAndFlush(
                    payment
            );

            // Act

            Optional<Payment> result =
                    paymentRepository.findByBookingId(
                            999999L
                    );

            // Assert

            assertThat(
                    result
            ).isEmpty();
        }
    }

    @Nested
    @DisplayName("Find Payment By Razorpay Order ID")
    class FindPaymentByRazorpayOrderIdTests {

        @Test
        @DisplayName(
                "should return payment when Razorpay order ID exists"
        )
        void shouldFindPaymentByRazorpayOrderId() {

            // Arrange

            paymentRepository.saveAndFlush(
                    payment
            );

            // Act

            Optional<Payment> result =
                    paymentRepository
                            .findByRazorpayOrderId(
                                    RAZORPAY_ORDER_ID
                            );

            // Assert

            assertThat(
                    result
            ).isPresent();

            Payment foundPayment =
                    result.get();

            assertThat(
                    foundPayment.getRazorpayOrderId()
            ).isEqualTo(
                    RAZORPAY_ORDER_ID
            );

            assertThat(
                    foundPayment.getBookingId()
            ).isEqualTo(
                    BOOKING_ID
            );

            assertThat(
                    foundPayment.getCustomerId()
            ).isEqualTo(
                    CUSTOMER_ID
            );
        }

        @Test
        @DisplayName(
                "should return empty when Razorpay order ID does not exist"
        )
        void shouldReturnEmptyWhenOrderIdDoesNotExist() {

            // Arrange

            paymentRepository.saveAndFlush(
                    payment
            );

            // Act

            Optional<Payment> result =
                    paymentRepository
                            .findByRazorpayOrderId(
                                    "order_unknown_999"
                            );

            // Assert

            assertThat(
                    result
            ).isEmpty();
        }
    }

    @Nested
    @DisplayName("Update Payment")
    class UpdatePaymentTests {

        @Test
        @DisplayName(
                "should update payment from CREATED to SUCCESS"
        )
        void shouldUpdatePaymentToSuccess() {

            // Arrange

            Payment savedPayment =
                    paymentRepository.saveAndFlush(
                            payment
                    );

            Long paymentId =
                    savedPayment.getId();

            savedPayment.setStatus(
                    PaymentStatus.SUCCESS
            );

            savedPayment.setRazorpayPaymentId(
                    "pay_test_456"
            );

            savedPayment.setRazorpaySignature(
                    "signature_test_789"
            );

            // Act

            paymentRepository.saveAndFlush(
                    savedPayment
            );

            Optional<Payment> result =
                    paymentRepository.findById(
                            paymentId
                    );

            // Assert

            assertThat(
                    result
            ).isPresent();

            Payment updatedPayment =
                    result.get();

            assertThat(
                    updatedPayment.getStatus()
            ).isEqualTo(
                    PaymentStatus.SUCCESS
            );

            assertThat(
                    updatedPayment.getRazorpayPaymentId()
            ).isEqualTo(
                    "pay_test_456"
            );

            assertThat(
                    updatedPayment.getRazorpaySignature()
            ).isEqualTo(
                    "signature_test_789"
            );
        }

        @Test
        @DisplayName(
                "should update payment from CREATED to FAILED"
        )
        void shouldUpdatePaymentToFailed() {

            // Arrange

            Payment savedPayment =
                    paymentRepository.saveAndFlush(
                            payment
                    );

            Long paymentId =
                    savedPayment.getId();

            savedPayment.setStatus(
                    PaymentStatus.FAILED
            );

            // Act

            paymentRepository.saveAndFlush(
                    savedPayment
            );

            Optional<Payment> result =
                    paymentRepository.findById(
                            paymentId
                    );

            // Assert

            assertThat(
                    result
            ).isPresent();

            assertThat(
                    result.get().getStatus()
            ).isEqualTo(
                    PaymentStatus.FAILED
            );
        }
    }

    @Nested
    @DisplayName("Delete Payment")
    class DeletePaymentTests {

        @Test
        @DisplayName(
                "should delete payment successfully"
        )
        void shouldDeletePayment() {

            // Arrange

            Payment savedPayment =
                    paymentRepository.saveAndFlush(
                            payment
                    );

            Long paymentId =
                    savedPayment.getId();

            // Act

            paymentRepository.delete(
                    savedPayment
            );

            paymentRepository.flush();

            Optional<Payment> result =
                    paymentRepository.findById(
                            paymentId
                    );

            // Assert

            assertThat(
                    result
            ).isEmpty();
        }
    }
}
