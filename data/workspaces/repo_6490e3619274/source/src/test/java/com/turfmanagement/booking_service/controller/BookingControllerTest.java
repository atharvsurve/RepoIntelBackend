package com.turfmanagement.booking_service.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.request.UpdateBookingStatusRequest;
import com.turfmanagement.booking_service.dto.response.BookingResponse;
import com.turfmanagement.booking_service.enums.BookingStatus;
import com.turfmanagement.booking_service.service.BookingService;

@ExtendWith(MockitoExtension.class)
class BookingControllerTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final Long BOOKING_ID = 18L;
    private static final Long TURF_ID = 2L;
    private static final LocalDate BOOKING_DATE =
            LocalDate.of(2026, 9, 20);

    @Mock
    private BookingService bookingService;

    private BookingController bookingController;

    @BeforeEach
    void setUp() {
        bookingController = new BookingController(bookingService);
    }

    @Nested
    @DisplayName("Create Booking")
    class CreateBookingTests {

        @Test
        @DisplayName("should return 201 when booking is created")
        void shouldCreateBooking() {
            CreateBookingRequest request = createBookingRequest();
            BookingResponse expected = createBookingResponse(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.PENDING
            );

            when(bookingService.createBooking(CUSTOMER_ID, request))
                    .thenReturn(expected);

            ResponseEntity<BookingResponse> response =
                    bookingController.createBooking(CUSTOMER_ID, request);

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.CREATED);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getBookingId())
                    .isEqualTo(BOOKING_ID);
            assertThat(response.getBody().getCustomerId())
                    .isEqualTo(CUSTOMER_ID);
            assertThat(response.getBody().getTurfId())
                    .isEqualTo(TURF_ID);
            assertThat(response.getBody().getBookingDate())
                    .isEqualTo(BOOKING_DATE);
            assertThat(response.getBody().getSlotIds())
                    .containsExactly(10L, 11L);
            assertThat(response.getBody().getAmount())
                    .isEqualTo(3600.0);
            assertThat(response.getBody().getStatus())
                    .isEqualTo(BookingStatus.PENDING);

            verify(bookingService).createBooking(CUSTOMER_ID, request);
        }

        @Test
        @DisplayName("should pass the exact customer ID and request to service")
        void shouldPassExactArgumentsToService() {
            CreateBookingRequest request = createBookingRequest();

            when(bookingService.createBooking(CUSTOMER_ID, request))
                    .thenReturn(createBookingResponse(
                            BOOKING_ID,
                            CUSTOMER_ID,
                            BookingStatus.PENDING
                    ));

            bookingController.createBooking(CUSTOMER_ID, request);

            verify(bookingService).createBooking(CUSTOMER_ID, request);
        }
    }

    @Nested
    @DisplayName("Get My Bookings")
    class GetMyBookingsTests {

        @Test
        @DisplayName("should return 200 and bookings for authenticated customer")
        void shouldGetMyBookings() {
            BookingResponse first = createBookingResponse(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.PENDING
            );
            BookingResponse second = createBookingResponse(
                    19L,
                    CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            );

            when(bookingService.getMyBookings(CUSTOMER_ID))
                    .thenReturn(List.of(first, second));

            ResponseEntity<List<BookingResponse>> response =
                    bookingController.getMyBookings(CUSTOMER_ID);

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody())
                    .isNotNull()
                    .hasSize(2);
            assertThat(response.getBody())
                    .extracting(BookingResponse::getCustomerId)
                    .containsOnly(CUSTOMER_ID);
            assertThat(response.getBody())
                    .extracting(BookingResponse::getBookingId)
                    .containsExactly(BOOKING_ID, 19L);

            verify(bookingService).getMyBookings(CUSTOMER_ID);
        }

        @Test
        @DisplayName("should return 200 and an empty list when customer has no bookings")
        void shouldReturnEmptyBookingList() {
            when(bookingService.getMyBookings(CUSTOMER_ID))
                    .thenReturn(List.of());

            ResponseEntity<List<BookingResponse>> response =
                    bookingController.getMyBookings(CUSTOMER_ID);

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody())
                    .isNotNull()
                    .isEmpty();

            verify(bookingService).getMyBookings(CUSTOMER_ID);
        }
    }

    @Nested
    @DisplayName("Get Booking By ID")
    class GetBookingTests {

        @Test
        @DisplayName("should return 200 and the owned booking")
        void shouldGetBooking() {
            BookingResponse expected = createBookingResponse(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.PENDING
            );

            when(bookingService.getBooking(BOOKING_ID, CUSTOMER_ID))
                    .thenReturn(expected);

            ResponseEntity<BookingResponse> response =
                    bookingController.getBooking(BOOKING_ID, CUSTOMER_ID);

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getBookingId())
                    .isEqualTo(BOOKING_ID);
            assertThat(response.getBody().getCustomerId())
                    .isEqualTo(CUSTOMER_ID);
            assertThat(response.getBody().getStatus())
                    .isEqualTo(BookingStatus.PENDING);

            verify(bookingService).getBooking(BOOKING_ID, CUSTOMER_ID);
        }
    }

    @Nested
    @DisplayName("Cancel Booking")
    class CancelBookingTests {

        @Test
        @DisplayName("should return 200 when booking is cancelled")
        void shouldCancelBooking() {
            ResponseEntity<String> response =
                    bookingController.cancelBooking(
                            BOOKING_ID,
                            CUSTOMER_ID
                    );

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody())
                    .isEqualTo("Booking Cancelled Successfully");

            verify(bookingService).cancelBooking(
                    BOOKING_ID,
                    CUSTOMER_ID
            );
        }
    }

    @Nested
    @DisplayName("Internal Booking Status Update")
    class UpdateBookingStatusTests {

        @Test
        @DisplayName("should return 200 when booking is confirmed")
        void shouldConfirmBooking() {
            UpdateBookingStatusRequest request =
                    new UpdateBookingStatusRequest();
            request.setStatus(BookingStatus.CONFIRMED);

            ResponseEntity<String> response =
                    bookingController.updateBookingStatus(
                            BOOKING_ID,
                            CUSTOMER_ID,
                            request
                    );

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody())
                    .isEqualTo(
                            "Booking status updated successfully to CONFIRMED"
                    );

            verify(bookingService).updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            );
        }

        @Test
        @DisplayName("should return 200 when payment flow cancels booking")
        void shouldCancelBookingFromPaymentFlow() {
            UpdateBookingStatusRequest request =
                    new UpdateBookingStatusRequest();
            request.setStatus(BookingStatus.CANCELLED);

            ResponseEntity<String> response =
                    bookingController.updateBookingStatus(
                            BOOKING_ID,
                            CUSTOMER_ID,
                            request
                    );

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody())
                    .isEqualTo(
                            "Booking status updated successfully to CANCELLED"
                    );

            verify(bookingService).updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CANCELLED
            );
        }
    }

    @Nested
    @DisplayName("Get All Bookings")
    class GetAllBookingsTests {

        @Test
        @DisplayName("should return 200 and all bookings for admin endpoint")
        void shouldGetAllBookings() {
            BookingResponse first = createBookingResponse(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.PENDING
            );
            BookingResponse second = createBookingResponse(
                    19L,
                    9L,
                    BookingStatus.CONFIRMED
            );

            when(bookingService.getAllBookings())
                    .thenReturn(List.of(first, second));

            ResponseEntity<List<BookingResponse>> response =
                    bookingController.getAllBookings();

            assertThat(response.getStatusCode())
                    .isEqualTo(HttpStatus.OK);
            assertThat(response.getBody())
                    .isNotNull()
                    .hasSize(2);
            assertThat(response.getBody())
                    .extracting(BookingResponse::getBookingId)
                    .containsExactly(BOOKING_ID, 19L);

            verify(bookingService).getAllBookings();
        }
    }

    private CreateBookingRequest createBookingRequest() {
        CreateBookingRequest request = new CreateBookingRequest();
        request.setTurfId(TURF_ID);
        request.setBookingDate(BOOKING_DATE);
        request.setSlotIds(List.of(10L, 11L));
        return request;
    }

    private BookingResponse createBookingResponse(
            Long bookingId,
            Long customerId,
            BookingStatus status) {

        BookingResponse response = new BookingResponse();
        response.setBookingId(bookingId);
        response.setCustomerId(customerId);
        response.setTurfId(TURF_ID);
        response.setBookingDate(BOOKING_DATE);
        response.setSlotIds(List.of(10L, 11L));
        response.setAmount(3600.0);
        response.setStatus(status);
        return response;
    }
}

