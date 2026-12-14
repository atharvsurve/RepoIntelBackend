package com.turfmanagement.booking_service.exception;

import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.stream.Collectors;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.lang.Nullable;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.context.request.ServletWebRequest;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;

@RestControllerAdvice
public class GlobalExceptionHandler
        extends ResponseEntityExceptionHandler {

    /*
     * Handles cases where the requested booking does not exist.
     */
    @ExceptionHandler(BookingNotFoundException.class)
    public ResponseEntity<Object> handleBookingNotFound(
            BookingNotFoundException exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.NOT_FOUND,
                exception.getMessage(),
                getRequestPath(request)
        );
    }

    /*
     * Handles access to another customer's booking.
     */
    @ExceptionHandler(BookingAccessDeniedException.class)
    public ResponseEntity<Object> handleBookingAccessDenied(
            BookingAccessDeniedException exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.FORBIDDEN,
                exception.getMessage(),
                getRequestPath(request)
        );
    }

    /*
     * Handles attempts to cancel an already-cancelled booking.
     */
    @ExceptionHandler(BookingAlreadyCancelledException.class)
    public ResponseEntity<Object>
    handleBookingAlreadyCancelled(
            BookingAlreadyCancelledException exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.CONFLICT,
                exception.getMessage(),
                getRequestPath(request)
        );
    }

    /*
     * Handles an attempt to reserve an occupied Turf slot.
     */
    @ExceptionHandler(SlotAlreadyBookedException.class)
    public ResponseEntity<Object> handleSlotAlreadyBooked(
            SlotAlreadyBookedException exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.CONFLICT,
                exception.getMessage(),
                getRequestPath(request)
        );
    }

    /*
     * Handles business validation performed by BookingServiceImpl.
     *
     * Examples:
     * - Turf ID is required
     * - booking date is in the past
     * - duplicate slot IDs
     * - invalid slot range
     * - missing new booking status
     */
    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<Object> handleIllegalArgument(
            IllegalArgumentException exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.BAD_REQUEST,
                exception.getMessage(),
                getRequestPath(request)
        );
    }

    /*
     * Handles invalid booking status transitions.
     *
     * Examples:
     * - CANCELLED to CONFIRMED
     * - CONFIRMED to CANCELLED through payment failure
     */
    @ExceptionHandler(IllegalStateException.class)
    public ResponseEntity<Object> handleIllegalState(
            IllegalStateException exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.CONFLICT,
                exception.getMessage(),
                getRequestPath(request)
        );
    }

    /*
     * Handles a missing required header.
     *
     * Example:
     * X-Customer-Id is not present.
     */
    @ExceptionHandler(MissingRequestHeaderException.class)
    public ResponseEntity<Object> handleMissingRequestHeader(
            MissingRequestHeaderException exception,
            WebRequest request) {

        String message =
                "Required request header '"
                        + exception.getHeaderName()
                        + "' is missing";

        return buildErrorResponse(
                HttpStatus.BAD_REQUEST,
                message,
                getRequestPath(request)
        );
    }

    /*
     * Handles an invalid path variable or request parameter type.
     *
     * Example:
     * /api/bookings/not-a-number
     */
    @ExceptionHandler(MethodArgumentTypeMismatchException.class)
    public ResponseEntity<Object>
    handleMethodArgumentTypeMismatch(
            MethodArgumentTypeMismatchException exception,
            WebRequest request) {

        String message =
                "Invalid value '"
                        + exception.getValue()
                        + "' for parameter '"
                        + exception.getName()
                        + "'";

        return buildErrorResponse(
                HttpStatus.BAD_REQUEST,
                message,
                getRequestPath(request)
        );
    }

    /*
     * Handles DTO validation failures caused by @Valid.
     *
     * Examples:
     * - missing Turf ID
     * - missing booking date
     * - past booking date
     * - empty slot list
     */
    @Override
    protected ResponseEntity<Object>
    handleMethodArgumentNotValid(
            MethodArgumentNotValidException exception,
            HttpHeaders headers,
            HttpStatusCode status,
            WebRequest request) {

        String message =
                exception.getBindingResult()
                        .getFieldErrors()
                        .stream()
                        .map(this::formatFieldError)
                        .collect(
                                Collectors.joining(", ")
                        );

        return buildErrorResponse(
                HttpStatus.BAD_REQUEST,
                message,
                getRequestPath(request)
        );
    }

    /*
     * Handles malformed or unreadable JSON.
     *
     */
    @Override
    protected ResponseEntity<Object>
    handleHttpMessageNotReadable(
            HttpMessageNotReadableException exception,
            HttpHeaders headers,
            HttpStatusCode status,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.BAD_REQUEST,
                "Malformed or unreadable JSON request",
                getRequestPath(request)
        );
    }

    /*
     * Final safety net for unexpected runtime errors.
     *
     * Do not expose the complete internal exception message
     * to production clients.
     */
    @ExceptionHandler(Exception.class)
    public ResponseEntity<Object> handleUnexpectedException(
            Exception exception,
            WebRequest request) {

        return buildErrorResponse(
                HttpStatus.INTERNAL_SERVER_ERROR,
                "An unexpected internal error occurred",
                getRequestPath(request)
        );
    }

    private String formatFieldError(
            FieldError fieldError) {

        return fieldError.getField()
                + ": "
                + fieldError.getDefaultMessage();
    }

    private String getRequestPath(
            WebRequest request) {

        if (request
                instanceof ServletWebRequest servletRequest) {

            return servletRequest
                    .getRequest()
                    .getRequestURI();
        }

        return "";
    }

    private ResponseEntity<Object> buildErrorResponse(
            HttpStatus status,
            @Nullable String message,
            String path) {

        Map<String, Object> body =
                new LinkedHashMap<>();

        body.put(
                "timestamp",
                LocalDateTime.now(ZoneId.of("Asia/Kolkata"))
        );

        body.put(
                "status",
                status.value()
        );

        body.put(
                "error",
                status.getReasonPhrase()
        );

        body.put(
                "message",
                message
        );

        body.put(
                "path",
                path
        );

        return ResponseEntity
                .status(status)
                .body(body);
    }
}