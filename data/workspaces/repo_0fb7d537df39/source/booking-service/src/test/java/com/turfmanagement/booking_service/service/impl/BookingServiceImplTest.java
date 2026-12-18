package com.turfmanagement.booking_service.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentCaptor.forClass;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.turfmanagement.booking_service.client.TurfClient;
import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.response.BookingResponse;
import com.turfmanagement.booking_service.dto.response.TurfResponse;
import com.turfmanagement.booking_service.entity.Booking;
import com.turfmanagement.booking_service.entity.BookingSlot;
import com.turfmanagement.booking_service.enums.BookingStatus;
import com.turfmanagement.booking_service.exception.BookingAccessDeniedException;
import com.turfmanagement.booking_service.exception.BookingAlreadyCancelledException;
import com.turfmanagement.booking_service.exception.BookingNotFoundException;
import com.turfmanagement.booking_service.exception.SlotAlreadyBookedException;
import com.turfmanagement.booking_service.repository.BookingRepository;
import com.turfmanagement.booking_service.repository.BookingSlotRepository;

@ExtendWith(MockitoExtension.class)
class BookingServiceImplTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final Long OTHER_CUSTOMER_ID = 99L;
    private static final Long BOOKING_ID = 18L;
    private static final Long TURF_ID = 2L;
    private static final LocalDate BOOKING_DATE = LocalDate.now().plusDays(10);

    @Mock
    private BookingSlotRepository bookingSlotRepository;

    @Mock
    private BookingRepository bookingRepository;

    @Mock
    private TurfClient turfClient;

    private BookingServiceImpl bookingService;

    @BeforeEach
    void setUp() {
        bookingService = new BookingServiceImpl(
                bookingSlotRepository,
                bookingRepository,
                turfClient
        );
    }

    @Nested
    @DisplayName("Create booking")
    class CreateBookingTests {

        @Test
        @DisplayName("should create a PENDING booking and persist selected slots")
        void shouldCreateBooking() {
            CreateBookingRequest request = createRequest(List.of(10L, 11L));
            TurfResponse turf = createTurfResponse(1800.0);

            when(turfClient.getTurf(TURF_ID)).thenReturn(turf);
            when(bookingSlotRepository.existsByTurfIdAndBookingDateAndSlotId(
                    TURF_ID, BOOKING_DATE, 10L)).thenReturn(false);
            when(bookingSlotRepository.existsByTurfIdAndBookingDateAndSlotId(
                    TURF_ID, BOOKING_DATE, 11L)).thenReturn(false);
            when(bookingRepository.save(any(Booking.class)))
                    .thenAnswer(invocation -> {
                        Booking booking = invocation.getArgument(0);
                        booking.setId(BOOKING_ID);
                        return booking;
                    });
            when(bookingSlotRepository.findByBookingId(BOOKING_ID))
                    .thenReturn(List.of(
                            createBookingSlot(BOOKING_ID, 11L),
                            createBookingSlot(BOOKING_ID, 10L)
                    ));

            BookingResponse response = bookingService.createBooking(CUSTOMER_ID, request);

            assertThat(response.getBookingId()).isEqualTo(BOOKING_ID);
            assertThat(response.getCustomerId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getTurfId()).isEqualTo(TURF_ID);
            assertThat(response.getBookingDate()).isEqualTo(BOOKING_DATE);
            assertThat(response.getAmount()).isEqualTo(3600.0);
            assertThat(response.getStatus()).isEqualTo(BookingStatus.PENDING);
            assertThat(response.getSlotIds()).containsExactly(10L, 11L);

            ArgumentCaptor<Booking> bookingCaptor = forClass(Booking.class);
            verify(bookingRepository).save(bookingCaptor.capture());

            Booking persistedBooking = bookingCaptor.getValue();
            assertThat(persistedBooking.getCustomerId()).isEqualTo(CUSTOMER_ID);
            assertThat(persistedBooking.getTurfId()).isEqualTo(TURF_ID);
            assertThat(persistedBooking.getAmount()).isEqualTo(3600.0);
            assertThat(persistedBooking.getStatus()).isEqualTo(BookingStatus.PENDING);

            ArgumentCaptor<BookingSlot> slotCaptor = forClass(BookingSlot.class);
            verify(bookingSlotRepository, times(2)).save(slotCaptor.capture());
            assertThat(slotCaptor.getAllValues())
                    .extracting(BookingSlot::getSlotId)
                    .containsExactly(10L, 11L);
        }

        @Test
        @DisplayName("should reject a null Turf ID before calling dependencies")
        void shouldRejectNullTurfId() {
            CreateBookingRequest request = createRequest(List.of(10L));
            request.setTurfId(null);

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("Turf ID is required");

            verifyNoInteractions(turfClient, bookingRepository, bookingSlotRepository);
        }

        @Test
        @DisplayName("should reject a missing booking date")
        void shouldRejectMissingBookingDate() {
            CreateBookingRequest request = createRequest(List.of(10L));
            request.setBookingDate(null);

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("Booking date is required");

            verifyNoInteractions(turfClient, bookingRepository, bookingSlotRepository);
        }

        @Test
        @DisplayName("should reject a past booking date")
        void shouldRejectPastBookingDate() {
            CreateBookingRequest request = createRequest(List.of(10L));
            request.setBookingDate(LocalDate.now().minusDays(1));

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("Booking date cannot be in the past");

            verifyNoInteractions(turfClient, bookingRepository, bookingSlotRepository);
        }

        @Test
        @DisplayName("should reject an empty slot list")
        void shouldRejectEmptySlots() {
            CreateBookingRequest request = createRequest(List.of());

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("At least one slot must be selected");

            verifyNoInteractions(turfClient, bookingRepository, bookingSlotRepository);
        }

        @Test
        @DisplayName("should reject duplicate slot IDs")
        void shouldRejectDuplicateSlots() {
            CreateBookingRequest request = createRequest(List.of(10L, 10L));

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("Duplicate slot IDs are not allowed");

            verifyNoInteractions(turfClient, bookingRepository, bookingSlotRepository);
        }

        @Test
        @DisplayName("should reject a slot ID outside the supported range")
        void shouldRejectInvalidSlotRange() {
            CreateBookingRequest request = createRequest(List.of(25L));

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("Slot ID must be between 1 and 24. Invalid slot ID: 25");

            verifyNoInteractions(turfClient, bookingRepository, bookingSlotRepository);
        }

        @Test
        @DisplayName("should reject an already-booked slot and not persist the booking")
        void shouldRejectAlreadyBookedSlot() {
            CreateBookingRequest request = createRequest(List.of(10L));
            when(turfClient.getTurf(TURF_ID)).thenReturn(createTurfResponse(1800.0));
            when(bookingSlotRepository.existsByTurfIdAndBookingDateAndSlotId(
                    TURF_ID, BOOKING_DATE, 10L)).thenReturn(true);

            assertThatThrownBy(() -> bookingService.createBooking(CUSTOMER_ID, request))
                    .isInstanceOf(SlotAlreadyBookedException.class)
                    .hasMessageContaining("Slot 10 is already booked")
                    .hasMessageContaining("turf 2");

            verify(bookingRepository, never()).save(any(Booking.class));
            verify(bookingSlotRepository, never()).save(any(BookingSlot.class));
        }
    }

    @Nested
    @DisplayName("Get booking")
    class GetBookingTests {

        @Test
        @DisplayName("should return an owned booking with sorted slot IDs")
        void shouldReturnOwnedBooking() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));
            when(bookingSlotRepository.findByBookingId(BOOKING_ID))
                    .thenReturn(List.of(
                            createBookingSlot(BOOKING_ID, 12L),
                            createBookingSlot(BOOKING_ID, 10L)
                    ));

            BookingResponse response = bookingService.getBooking(BOOKING_ID, CUSTOMER_ID);

            assertThat(response.getBookingId()).isEqualTo(BOOKING_ID);
            assertThat(response.getCustomerId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getSlotIds()).containsExactly(10L, 12L);
        }

        @Test
        @DisplayName("should throw when booking does not exist")
        void shouldThrowWhenBookingDoesNotExist() {
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.empty());

            assertThatThrownBy(() -> bookingService.getBooking(BOOKING_ID, CUSTOMER_ID))
                    .isInstanceOf(BookingNotFoundException.class)
                    .hasMessage("Booking not found with id: 18");

            verify(bookingSlotRepository, never()).findByBookingId(any());
        }

        @Test
        @DisplayName("should deny access to another customer's booking")
        void shouldDenyAnotherCustomer() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.getBooking(BOOKING_ID, OTHER_CUSTOMER_ID))
                    .isInstanceOf(BookingAccessDeniedException.class)
                    .hasMessage("You cannot access another customer's booking");

            verify(bookingSlotRepository, never()).findByBookingId(any());
        }
    }

    @Nested
    @DisplayName("Get booking collections")
    class CollectionTests {

        @Test
        @DisplayName("should return only the customer's bookings")
        void shouldReturnMyBookings() {
            Booking first = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            Booking second = createBooking(CUSTOMER_ID, BookingStatus.CONFIRMED);
            second.setId(19L);

            when(bookingRepository.findByCustomerId(CUSTOMER_ID))
                    .thenReturn(List.of(first, second));
            when(bookingSlotRepository.findByBookingId(BOOKING_ID))
                    .thenReturn(List.of(createBookingSlot(BOOKING_ID, 10L)));
            when(bookingSlotRepository.findByBookingId(19L))
                    .thenReturn(List.of(createBookingSlot(19L, 11L)));

            List<BookingResponse> responses = bookingService.getMyBookings(CUSTOMER_ID);

            assertThat(responses).hasSize(2);
            assertThat(responses)
                    .extracting(BookingResponse::getCustomerId)
                    .containsOnly(CUSTOMER_ID);
            verify(bookingRepository).findByCustomerId(CUSTOMER_ID);
        }

        @Test
        @DisplayName("should return all bookings for administrative use")
        void shouldReturnAllBookings() {
            Booking first = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            Booking second = createBooking(OTHER_CUSTOMER_ID, BookingStatus.CONFIRMED);
            second.setId(19L);

            when(bookingRepository.findAll()).thenReturn(List.of(first, second));
            when(bookingSlotRepository.findByBookingId(BOOKING_ID)).thenReturn(List.of());
            when(bookingSlotRepository.findByBookingId(19L)).thenReturn(List.of());

            List<BookingResponse> responses = bookingService.getAllBookings();

            assertThat(responses).hasSize(2);
            assertThat(responses)
                    .extracting(BookingResponse::getCustomerId)
                    .containsExactly(CUSTOMER_ID, OTHER_CUSTOMER_ID);
        }
    }

    @Nested
    @DisplayName("Cancel booking")
    class CancelBookingTests {

        @Test
        @DisplayName("should cancel an owned PENDING booking")
        void shouldCancelOwnedBooking() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));
            when(bookingRepository.save(booking)).thenReturn(booking);

            bookingService.cancelBooking(BOOKING_ID, CUSTOMER_ID);

            assertThat(booking.getStatus()).isEqualTo(BookingStatus.CANCELLED);
            verify(bookingRepository).save(booking);
        }

        @Test
        @DisplayName("should deny cancellation by another customer")
        void shouldDenyCancellationByAnotherCustomer() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.cancelBooking(BOOKING_ID, OTHER_CUSTOMER_ID))
                    .isInstanceOf(BookingAccessDeniedException.class)
                    .hasMessage("You cannot cancel another customer's booking");

            verify(bookingRepository, never()).save(any(Booking.class));
        }

        @Test
        @DisplayName("should reject cancellation when already cancelled")
        void shouldRejectAlreadyCancelledBooking() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.CANCELLED);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.cancelBooking(BOOKING_ID, CUSTOMER_ID))
                    .isInstanceOf(BookingAlreadyCancelledException.class)
                    .hasMessage("Booking is already cancelled");

            verify(bookingRepository, never()).save(any(Booking.class));
        }
    }

    @Nested
    @DisplayName("Update booking status")
    class UpdateBookingStatusTests {

        @Test
        @DisplayName("should change PENDING booking to CONFIRMED")
        void shouldConfirmPendingBooking() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            bookingService.updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            );

            assertThat(booking.getStatus()).isEqualTo(BookingStatus.CONFIRMED);
            verify(bookingRepository).save(booking);
        }

        @Test
        @DisplayName("should change PENDING booking to CANCELLED")
        void shouldCancelPendingBookingFromPaymentFlow() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            bookingService.updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CANCELLED
            );

            assertThat(booking.getStatus()).isEqualTo(BookingStatus.CANCELLED);
            verify(bookingRepository).save(booking);
        }

        @Test
        @DisplayName("should treat repeated CONFIRMED update as idempotent")
        void shouldTreatRepeatedConfirmationAsIdempotent() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.CONFIRMED);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            bookingService.updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            );

            verify(bookingRepository, never()).save(any(Booking.class));
        }

        @Test
        @DisplayName("should reject confirming a cancelled booking")
        void shouldRejectConfirmingCancelledBooking() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.CANCELLED);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            ))
                    .isInstanceOf(IllegalStateException.class)
                    .hasMessage("A cancelled booking cannot be confirmed");

            verify(bookingRepository, never()).save(any(Booking.class));
        }

        @Test
        @DisplayName("should reject payment-failure cancellation of a confirmed booking")
        void shouldRejectCancellingConfirmedBooking() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.CONFIRMED);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    BookingStatus.CANCELLED
            ))
                    .isInstanceOf(IllegalStateException.class)
                    .hasMessage("A confirmed booking cannot be cancelled by a payment failure");

            verify(bookingRepository, never()).save(any(Booking.class));
        }

        @Test
        @DisplayName("should reject a null new status")
        void shouldRejectNullStatus() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.updateBookingStatus(
                    BOOKING_ID,
                    CUSTOMER_ID,
                    null
            ))
                    .isInstanceOf(IllegalArgumentException.class)
                    .hasMessage("New booking status is required");

            verify(bookingRepository, never()).save(any(Booking.class));
        }

        @Test
        @DisplayName("should deny status updates for another customer's booking")
        void shouldDenyAnotherCustomerStatusUpdate() {
            Booking booking = createBooking(CUSTOMER_ID, BookingStatus.PENDING);
            when(bookingRepository.findById(BOOKING_ID)).thenReturn(Optional.of(booking));

            assertThatThrownBy(() -> bookingService.updateBookingStatus(
                    BOOKING_ID,
                    OTHER_CUSTOMER_ID,
                    BookingStatus.CONFIRMED
            ))
                    .isInstanceOf(BookingAccessDeniedException.class)
                    .hasMessage("You cannot update another customer's booking");

            verify(bookingRepository, never()).save(any(Booking.class));
        }
    }

    private CreateBookingRequest createRequest(List<Long> slotIds) {
        CreateBookingRequest request = new CreateBookingRequest();
        request.setTurfId(TURF_ID);
        request.setBookingDate(BOOKING_DATE);
        request.setSlotIds(slotIds);
        return request;
    }

    private TurfResponse createTurfResponse(Double pricePerHour) {
        TurfResponse turf = new TurfResponse();
        turf.setId(TURF_ID);
        turf.setPricePerHour(pricePerHour);
        return turf;
    }

    private Booking createBooking(Long customerId, BookingStatus status) {
        Booking booking = new Booking();
        booking.setId(BOOKING_ID);
        booking.setCustomerId(customerId);
        booking.setTurfId(TURF_ID);
        booking.setBookingDate(BOOKING_DATE);
        booking.setAmount(1800.0);
        booking.setStatus(status);
        return booking;
    }

    private BookingSlot createBookingSlot(Long bookingId, Long slotId) {
        BookingSlot slot = new BookingSlot();
        slot.setBookingId(bookingId);
        slot.setTurfId(TURF_ID);
        slot.setBookingDate(BOOKING_DATE);
        slot.setSlotId(slotId);
        return slot;
    }
}

