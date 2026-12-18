package com.turfmanagement.booking_service.service.impl;

import com.turfmanagement.booking_service.dto.response.TurfSlotResponse;
import com.turfmanagement.booking_service.exception.BookingAccessDeniedException;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.List;

import com.turfmanagement.booking_service.entity.BookingSlot;
import com.turfmanagement.booking_service.repository.BookingSlotRepository;
import lombok.Data;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import com.turfmanagement.booking_service.client.TurfClient;
import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.response.BookingResponse;
import com.turfmanagement.booking_service.dto.response.TurfResponse;
import com.turfmanagement.booking_service.entity.Booking;
import com.turfmanagement.booking_service.enums.BookingStatus;
import com.turfmanagement.booking_service.exception.BookingAlreadyCancelledException;
import com.turfmanagement.booking_service.exception.BookingNotFoundException;
import com.turfmanagement.booking_service.exception.SlotAlreadyBookedException;
import com.turfmanagement.booking_service.repository.BookingRepository;
import com.turfmanagement.booking_service.service.BookingService;

import jakarta.transaction.Transactional;

@Service
@Data
public class BookingServiceImpl implements BookingService {
    private final BookingSlotRepository bookingSlotRepository;
    private final BookingRepository bookingRepository;
    private final TurfClient turfClient;
    @Value(
            "${booking.payment-timeout-minutes:15}"
    )
    private long paymentTimeoutMinutes;
    public BookingServiceImpl(
            BookingSlotRepository bookingSlotRepository,
            BookingRepository bookingRepository,

            TurfClient turfClient) {

        this.bookingSlotRepository = bookingSlotRepository;
        this.bookingRepository = bookingRepository;
        this.turfClient = turfClient;
    }

    private void validateBookingRequest(
            CreateBookingRequest request) {

        if (request.getTurfId() == null) {
            throw new IllegalArgumentException(
                    "Turf ID is required"
            );
        }

        if (request.getBookingDate() == null) {
            throw new IllegalArgumentException(
                    "Booking date is required"
            );
        }

        /*
         * Today and future dates are allowed.
         * Past dates are rejected.
         */
        if (request.getBookingDate()
                .isBefore(LocalDate.now(ZoneId.of("Asia/Kolkata")))) {

            throw new IllegalArgumentException(
                    "Booking date cannot be in the past"
            );
        }

        if (request.getSlotIds() == null
                || request.getSlotIds().isEmpty()) {

            throw new IllegalArgumentException(
                    "At least one slot must be selected"
            );
        }

        /*
         * Prevent duplicate slots such as [8, 8, 9].
         */
        long uniqueSlotCount =
                request.getSlotIds()
                        .stream()
                        .distinct()
                        .count();

        if (uniqueSlotCount
                != request.getSlotIds().size()) {

            throw new IllegalArgumentException(
                    "Duplicate slot IDs are not allowed"
            );
        }

        /*
         * There are 24 one-hour slots per day.
         * Valid slot IDs are from 1 to 24.
         */
        for (Long slotId : request.getSlotIds()) {

            if (slotId == null
                    || slotId < 1
                    || slotId > 24) {

                throw new IllegalArgumentException(
                        "Slot ID must be between 1 and 24. "
                                + "Invalid slot ID: "
                                + slotId
                );
            }
        }
    }

    @Transactional
    @Override
    public BookingResponse getBooking(
            Long bookingId,
            Long customerId) {

        Booking booking =
                bookingRepository.findById(bookingId)
                        .orElseThrow(() ->
                                new BookingNotFoundException(
                                        "Booking not found with id: "
                                                + bookingId
                                )
                        );

        if (!booking.getCustomerId().equals(customerId)) {
            throw new BookingAccessDeniedException(
                    "You cannot access another customer's booking"
            );
        }

        return mapToResponse(booking);
    }

    @Override
    public List<BookingResponse> getMyBookings(
            Long customerId) {

        return bookingRepository
                .findByCustomerId(customerId)
                .stream()
                .map(this::mapToResponse)
                .toList();
    }

    @Override
    @Transactional
    public List<BookingResponse> getBookingsByTurf(
            Long turfId,
            Long authenticatedUserId,
            String userRole
    ) {

        if (turfId == null || turfId <= 0) {
            throw new IllegalArgumentException(
                    "A valid Turf ID is required"
            );
        }

        if (authenticatedUserId == null) {
            throw new IllegalArgumentException(
                    "Authenticated user ID is required"
            );
        }

        if (
                userRole == null ||
                        userRole.isBlank()
        ) {
            throw new BookingAccessDeniedException(
                    "Authenticated user role is required"
            );
        }
        String normalizedRole =
                userRole
                        .trim()
                        .toUpperCase()
                        .replace("ROLE_", "");


        TurfResponse turf =
                turfClient.getTurf(
                        turfId
                );

        if (turf == null) {
            throw new IllegalArgumentException(
                    "Unable to retrieve Turf with ID: "
                            + turfId
            );
        }

        if ("OWNER".equals(normalizedRole)) {

            if (
                    turf.getOwnerId() == null ||
                            !authenticatedUserId.equals(
                                    turf.getOwnerId()
                            )
            ) {
                throw new BookingAccessDeniedException(
                        "You are not allowed to view bookings "
                                + "for Turf with ID: "
                                + turfId
                );
            }

        } else if (
                !"CUSTOMER".equals(normalizedRole) &&
                        !"ADMIN".equals(normalizedRole)
        ) {

            throw new BookingAccessDeniedException(
                    "Your role is not allowed to view Turf bookings"
            );
        }

        return bookingRepository
                .findByTurfId(
                        turfId
                )
                .stream()
                .map(
                        this::mapToResponse
                )
                .toList();
    }
    @Override
    @Transactional
    public BookingResponse createBooking(Long customerId,
                                         CreateBookingRequest request) {

        /*
         * 1. Validate booking date, slot IDs,
         * duplicates and allowed slot range.
         */
        validateBookingRequest(request);

        /*
         * 2. Get Turf details and price from Turf Service.
         */
        TurfResponse turf =
                turfClient.getTurf(request.getTurfId());

        /*
         * 3. Check whether any selected slot is already
         * reserved for the same turf and date.
         *
         * The same slot ID can be used:
         * - on a different date
         * - for a different turf
         */
        for (Long slotId : request.getSlotIds()) {

            boolean alreadyBooked =
                    bookingSlotRepository
                            .existsByTurfIdAndBookingDateAndSlotId(
                                    request.getTurfId(),
                                    request.getBookingDate(),
                                    slotId
                            );

            if (alreadyBooked) {
                throw new SlotAlreadyBookedException(
                        "Slot " + slotId
                                + " is already booked for turf "
                                + request.getTurfId()
                                + " on "
                                + request.getBookingDate()
                );
            }
        }

        /*
         * 4. Each slot represents one hour.
         */
        double totalAmount =
                turf.getPricePerHour()
                        * request.getSlotIds().size();

        /*
         * 5. Create the Booking entity.
         */
        Booking booking = new Booking();

        booking.setCustomerId(customerId);

        booking.setTurfId(
                request.getTurfId()
        );

        /*
         * Use the date supplied in the request.
         */
        booking.setBookingDate(
                request.getBookingDate()
        );

        booking.setAmount(totalAmount);

        /*
         * Booking remains PENDING until
         * Razorpay payment succeeds.
         */
        booking.setStatus(
                BookingStatus.PENDING
        );
        booking.setExpiresAt(
                Instant.now()
                        .plus(
                                paymentTimeoutMinutes,
                                ChronoUnit.MINUTES
                        )
        );
        /*
         * 6. Save the main booking first.
         */
        Booking savedBooking =
                bookingRepository.save(booking);

        /*
         * 7. Save every selected slot against
         * the booking, turf and booking date.
         */
        for (Long slotId : request.getSlotIds()) {

            BookingSlot bookingSlot =
                    new BookingSlot();

            bookingSlot.setBookingId(
                    savedBooking.getId()
            );

            bookingSlot.setTurfId(
                    request.getTurfId()
            );

            bookingSlot.setBookingDate(
                    request.getBookingDate()
            );

            bookingSlot.setSlotId(slotId);

            bookingSlotRepository.save(
                    bookingSlot
            );
        }

        /*
         * 8. Return the saved booking.
         */
        return mapToResponse(savedBooking);
    }



    @Override
    public List<BookingResponse> getAllBookings() {

        return bookingRepository.findAll()
                .stream()
                .map(this::mapToResponse)
                .toList();
    }

    @Override
    @Transactional
    public void cancelBooking(
            Long bookingId,
            Long customerId,
            String role
    ) {

        boolean isAdmin =
                "ADMIN".equalsIgnoreCase(role);

        Booking booking =
                bookingRepository
                        .findById(bookingId)
                        .orElseThrow(() ->
                                new BookingNotFoundException(
                                        "Booking not found with id: "
                                                + bookingId
                                )
                        );

        if (!isAdmin
                && !booking.getCustomerId()
                .equals(customerId)) {

            throw new BookingAccessDeniedException(
                    "You cannot cancel another customer's booking"
            );
        }

        if (booking.getStatus()
                == BookingStatus.CANCELLED) {

            throw new BookingAlreadyCancelledException(
                    "Booking is already cancelled"
            );
        }

        booking.setStatus(
                BookingStatus.CANCELLED
        );

        bookingSlotRepository.deleteByBookingId(
                bookingId
        );

        bookingRepository.save(booking);
    }

    private BookingResponse mapToResponse(
            Booking booking) {

        BookingResponse response =
                new BookingResponse();

        response.setBookingId(
                booking.getId()
        );

        response.setCustomerId(
                booking.getCustomerId()
        );

        response.setTurfId(
                booking.getTurfId()
        );

        /*
         * This line was missing.
         */
        response.setBookingDate(
                booking.getBookingDate()
        );

        List<Long> slotIds =
                bookingSlotRepository
                        .findByBookingId(
                                booking.getId()
                        )
                        .stream()
                        .map(BookingSlot::getSlotId)
                        .sorted()
                        .toList();

        response.setSlotIds(slotIds);

        response.setAmount(
                booking.getAmount()
        );

        response.setStatus(
                booking.getStatus()
        );

        return response;
    }

    @Override
    @Transactional
    public void updateBookingStatus(
            Long bookingId,
            Long customerId,
            BookingStatus newStatus) {

        Booking booking =
                bookingRepository.findById(bookingId)
                        .orElseThrow(() ->
                                new BookingNotFoundException(
                                        "Booking not found with id: "
                                                + bookingId
                                )
                        );

        if (!booking.getCustomerId()
                .equals(customerId)) {

            throw new BookingAccessDeniedException(
                    "You are not allowed to update "
                            + "this booking"
            );
        }

        if (booking.getStatus()
                == BookingStatus.CANCELLED) {

            throw new IllegalStateException(
                    "Cancelled booking cannot be confirmed"
            );
        }

        boolean expired =
                booking.getStatus()
                        == BookingStatus.PENDING
                        && booking.getExpiresAt() != null
                        && !booking.getExpiresAt()
                        .isAfter(
                                Instant.now()
                        );

        if (expired) {

            booking.setStatus(
                    BookingStatus.CANCELLED
            );

            bookingSlotRepository
                    .deleteByBookingId(
                            bookingId
                    );

            bookingRepository.save(booking);

            throw new IllegalStateException(
                    "Payment time expired. "
                            + "The booking has been cancelled"
            );
        }

        booking.setStatus(newStatus);

        bookingRepository.save(booking);
    }

}