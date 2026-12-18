package com.turfmanagement.booking_service.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.LocalDate;
import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.response.BookingResponse;
import com.turfmanagement.booking_service.enums.BookingStatus;
import com.turfmanagement.booking_service.service.BookingService;

@WebMvcTest(BookingController.class)
@AutoConfigureMockMvc(addFilters = false)
class BookingControllerWebTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final Long BOOKING_ID = 18L;
    private static final Long TURF_ID = 2L;
    private static final LocalDate BOOKING_DATE = LocalDate.now().plusDays(10);

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private BookingService bookingService;

    @Nested
    @DisplayName("POST /api/bookings")
    class CreateBookingTests {

        @Test
        @DisplayName("should return 201 for a valid booking request")
        void shouldCreateBooking() throws Exception {
            when(bookingService.createBooking(
                    eq(CUSTOMER_ID),
                    any(CreateBookingRequest.class)
            )).thenReturn(createBookingResponse(BookingStatus.PENDING));

            mockMvc.perform(post("/api/bookings")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validBookingJson()))
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.bookingId").value(18))
                    .andExpect(jsonPath("$.customerId").value(5))
                    .andExpect(jsonPath("$.turfId").value(2))
                    .andExpect(jsonPath("$.slotIds[0]").value(10))
                    .andExpect(jsonPath("$.slotIds[1]").value(11))
                    .andExpect(jsonPath("$.amount").value(3600.0))
                    .andExpect(jsonPath("$.status").value("PENDING"));

            verify(bookingService).createBooking(
                    eq(CUSTOMER_ID),
                    any(CreateBookingRequest.class)
            );
        }

        @Test
        @DisplayName("should return 400 when customer header is missing")
        void shouldRejectMissingCustomerHeader() throws Exception {
            mockMvc.perform(post("/api/bookings")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validBookingJson()))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).createBooking(any(), any());
        }

        @Test
        @DisplayName("should return 400 when Turf ID is missing")
        void shouldRejectMissingTurfId() throws Exception {
            mockMvc.perform(post("/api/bookings")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "bookingDate":"%s",
                                      "slotIds":[10,11]
                                    }
                                    """.formatted(BOOKING_DATE)))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).createBooking(any(), any());
        }

        @Test
        @DisplayName("should return 400 when booking date is missing")
        void shouldRejectMissingBookingDate() throws Exception {
            mockMvc.perform(post("/api/bookings")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "turfId":2,
                                      "slotIds":[10,11]
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).createBooking(any(), any());
        }

        @Test
        @DisplayName("should return 400 when booking date is in the past")
        void shouldRejectPastBookingDate() throws Exception {
            String pastDate = LocalDate.now().minusDays(1).toString();

            mockMvc.perform(post("/api/bookings")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "turfId":2,
                                      "bookingDate":"%s",
                                      "slotIds":[10,11]
                                    }
                                    """.formatted(pastDate)))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).createBooking(any(), any());
        }

        @Test
        @DisplayName("should return 400 when slot list is empty")
        void shouldRejectEmptySlotList() throws Exception {
            mockMvc.perform(post("/api/bookings")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "turfId":2,
                                      "bookingDate":"%s",
                                      "slotIds":[]
                                    }
                                    """.formatted(BOOKING_DATE)))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).createBooking(any(), any());
        }

        @Test
        @DisplayName("should return 400 for malformed JSON")
        void shouldRejectMalformedJson() throws Exception {
            mockMvc.perform(post("/api/bookings")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{\"turfId\":}"))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).createBooking(any(), any());
        }
    }

    @Nested
    @DisplayName("GET /api/bookings/my")
    class GetMyBookingsTests {

        @Test
        void shouldReturnAuthenticatedCustomersBookings() throws Exception {
            when(bookingService.getMyBookings(CUSTOMER_ID))
                    .thenReturn(List.of(createBookingResponse(BookingStatus.PENDING)));

            mockMvc.perform(get("/api/bookings/my")
                            .header("X-Customer-Id", CUSTOMER_ID))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$").isArray())
                    .andExpect(jsonPath("$.length()").value(1))
                    .andExpect(jsonPath("$[0].customerId").value(5));

            verify(bookingService).getMyBookings(CUSTOMER_ID);
        }

        @Test
        void shouldRejectMissingCustomerHeader() throws Exception {
            mockMvc.perform(get("/api/bookings/my"))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).getMyBookings(any());
        }
    }

    @Nested
    @DisplayName("GET /api/bookings/{id}")
    class GetBookingTests {

        @Test
        void shouldReturnOwnedBooking() throws Exception {
            when(bookingService.getBooking(BOOKING_ID, CUSTOMER_ID))
                    .thenReturn(createBookingResponse(BookingStatus.PENDING));

            mockMvc.perform(get("/api/bookings/18")
                            .header("X-Customer-Id", CUSTOMER_ID))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.bookingId").value(18))
                    .andExpect(jsonPath("$.customerId").value(5));

            verify(bookingService).getBooking(BOOKING_ID, CUSTOMER_ID);
        }

        @Test
        void shouldRejectNonNumericBookingId() throws Exception {
            mockMvc.perform(get("/api/bookings/not-a-number")
                            .header("X-Customer-Id", CUSTOMER_ID))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).getBooking(any(), any());
        }
    }

    @Nested
    @DisplayName("PUT /api/bookings/{id}/cancel")
    class CancelBookingTests {

        @Test
        void shouldCancelOwnedBooking() throws Exception {
            mockMvc.perform(put("/api/bookings/18/cancel")
                            .header("X-Customer-Id", CUSTOMER_ID))
                    .andExpect(status().isOk())
                    .andExpect(content().string("Booking Cancelled Successfully"));

            verify(bookingService).cancelBooking(BOOKING_ID, CUSTOMER_ID);
        }

        @Test
        void shouldRejectMissingCustomerHeader() throws Exception {
            mockMvc.perform(put("/api/bookings/18/cancel"))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never()).cancelBooking(any(), any());
        }
    }

    @Nested
    @DisplayName("PUT /api/bookings/internal/{bookingId}/status")
    class UpdateBookingStatusTests {

        @Test
        void shouldConfirmBooking() throws Exception {
            mockMvc.perform(put("/api/bookings/internal/18/status")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "status":"CONFIRMED"
                                    }
                                    """))
                    .andExpect(status().isOk())
                    .andExpect(content().string(
                            "Booking status updated successfully to CONFIRMED"
                    ));

            verify(bookingService).updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            );
        }

        @Test
        void shouldCancelBookingFromPaymentFlow() throws Exception {
            mockMvc.perform(put("/api/bookings/internal/18/status")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "status":"CANCELLED"
                                    }
                                    """))
                    .andExpect(status().isOk())
                    .andExpect(content().string(
                            "Booking status updated successfully to CANCELLED"
                    ));

            verify(bookingService).updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CANCELLED
            );
        }

        @Test
        void shouldRejectMissingStatus() throws Exception {
            mockMvc.perform(put("/api/bookings/internal/18/status")
                            .header("X-Customer-Id", CUSTOMER_ID)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{}"))
                    .andExpect(status().isBadRequest());

            verify(bookingService, never())
                    .updateBookingStatus(any(), any(), any());
        }
    }

    @Nested
    @DisplayName("GET /api/bookings/admin/all")
    class GetAllBookingsTests {

        @Test
        void shouldReturnAllBookings() throws Exception {
            when(bookingService.getAllBookings())
                    .thenReturn(List.of(createBookingResponse(BookingStatus.PENDING)));

            mockMvc.perform(get("/api/bookings/admin/all"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$").isArray())
                    .andExpect(jsonPath("$[0].bookingId").value(18));

            verify(bookingService).getAllBookings();
        }
    }

    private BookingResponse createBookingResponse(BookingStatus status) {
        BookingResponse response = new BookingResponse();
        response.setBookingId(BOOKING_ID);
        response.setCustomerId(CUSTOMER_ID);
        response.setTurfId(TURF_ID);
        response.setBookingDate(BOOKING_DATE);
        response.setSlotIds(List.of(10L, 11L));
        response.setAmount(3600.0);
        response.setStatus(status);
        return response;
    }

    private String validBookingJson() {
        return """
                {
                  "turfId":2,
                  "bookingDate":"%s",
                  "slotIds":[10,11]
                }
                """.formatted(BOOKING_DATE);
    }
}
