package com.turfmanagement.booking_service.logging;

import java.util.Collection;
import java.util.Map;
import java.util.StringJoiner;

import org.aspectj.lang.JoinPoint;
import org.aspectj.lang.annotation.AfterReturning;
import org.aspectj.lang.annotation.AfterThrowing;
import org.aspectj.lang.annotation.Aspect;
import org.aspectj.lang.annotation.Before;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import com.turfmanagement.booking_service.dto.request.CreateBookingRequest;
import com.turfmanagement.booking_service.dto.request.UpdateBookingStatusRequest;

@Aspect
@Component
public class LoggingAspect {

    private static final Logger log =
            LoggerFactory.getLogger(LoggingAspect.class);

    private static final String SERVICE_NAME =
            "BOOKING-SERVICE";

    private static final int MAX_MESSAGE_LENGTH =
            500;

    /*
     * Runs before every public controller method.
     */
    @Before(
            "execution(public * "
                    + "com.turfmanagement.booking_service"
                    + ".controller..*(..))"
    )
    public void logBeforeController(
            JoinPoint joinPoint) {

        log.info(
                "[{}] CONTROLLER_REQUEST method={} arguments={}",
                SERVICE_NAME,
                getMethodName(joinPoint),
                sanitizeArguments(joinPoint.getArgs())
        );
    }

    /*
     * Runs after a controller method finishes successfully.
     */
    @AfterReturning(
            pointcut =
                    "execution(public * "
                            + "com.turfmanagement.booking_service"
                            + ".controller..*(..))",
            returning = "result"
    )
    public void logAfterController(
            JoinPoint joinPoint,
            Object result) {

        log.info(
                "[{}] CONTROLLER_RESPONSE method={} result={}",
                SERVICE_NAME,
                getMethodName(joinPoint),
                summarizeResult(result)
        );
    }

    /*
     * Runs before every public service implementation method.
     */
    @Before(
            "execution(public * "
                    + "com.turfmanagement.booking_service"
                    + ".service.impl..*(..))"
    )
    public void logBeforeService(
            JoinPoint joinPoint) {

        log.info(
                "[{}] SERVICE_START method={} arguments={}",
                SERVICE_NAME,
                getMethodName(joinPoint),
                sanitizeArguments(joinPoint.getArgs())
        );
    }

    /*
     * Runs after a service method finishes successfully.
     */
    @AfterReturning(
            pointcut =
                    "execution(public * "
                            + "com.turfmanagement.booking_service"
                            + ".service.impl..*(..))",
            returning = "result"
    )
    public void logAfterService(
            JoinPoint joinPoint,
            Object result) {

        log.info(
                "[{}] SERVICE_SUCCESS method={} result={}",
                SERVICE_NAME,
                getMethodName(joinPoint),
                summarizeResult(result)
        );
    }

    /*
     * Runs when a service implementation method throws
     * an exception.
     *
     * Only service exceptions are logged here to prevent
     * the same exception from being logged again when it
     * propagates through the controller.
     */
    @AfterThrowing(
            pointcut =
                    "execution(public * "
                            + "com.turfmanagement.booking_service"
                            + ".service.impl..*(..))",
            throwing = "exception"
    )
    public void logServiceException(
            JoinPoint joinPoint,
            Throwable exception) {

        log.error(
                "[{}] SERVICE_FAILED method={} "
                        + "exception={} message={}",
                SERVICE_NAME,
                getMethodName(joinPoint),
                exception.getClass().getSimpleName(),
                sanitizeText(exception.getMessage())
        );
    }

    /*
     * Builds a readable class and method name.
     *
     * Example:
     * BookingServiceImpl.createBooking
     */
    private String getMethodName(
            JoinPoint joinPoint) {

        String className =
                joinPoint.getSignature()
                        .getDeclaringType()
                        .getSimpleName();

        String methodName =
                joinPoint.getSignature()
                        .getName();

        return className + "." + methodName;
    }

    /*
     * Converts method arguments into a safe log value.
     */
    private String sanitizeArguments(
            Object[] arguments) {

        if (arguments == null
                || arguments.length == 0) {

            return "[]";
        }

        StringJoiner joiner =
                new StringJoiner(
                        ", ",
                        "[",
                        "]"
                );

        for (Object argument : arguments) {

            joiner.add(
                    sanitizeArgument(argument)
            );
        }

        return joiner.toString();
    }

    /*
     * Controls exactly what is written for each argument.
     *
     * Unknown complex objects are represented only by
     * their class names.
     */
    private String sanitizeArgument(
            Object argument) {

        if (argument == null) {
            return "null";
        }

        /*
         * Safe booking creation information.
         */
        if (argument
                instanceof CreateBookingRequest request) {

            return "CreateBookingRequest{"
                    + "turfId="
                    + request.getTurfId()
                    + ", bookingDate="
                    + request.getBookingDate()
                    + ", slotIds="
                    + request.getSlotIds()
                    + "}";
        }

        /*
         * Safe booking status information.
         */
        if (argument
                instanceof UpdateBookingStatusRequest request) {

            return "UpdateBookingStatusRequest{"
                    + "status="
                    + request.getStatus()
                    + "}";
        }

        /*
         * Numeric identifiers, booleans and enums
         * are safe to log.
         */
        if (argument instanceof Number
                || argument instanceof Boolean
                || argument instanceof Enum<?>) {

            return String.valueOf(argument);
        }

        /*
         * Do not log all collection elements.
         */
        if (argument
                instanceof Collection<?> collection) {

            return argument.getClass()
                    .getSimpleName()
                    + "{size="
                    + collection.size()
                    + "}";
        }

        /*
         * Maps can contain HTTP headers or credentials.
         * Log only their size.
         */
        if (argument
                instanceof Map<?, ?> map) {

            return "Map{size="
                    + map.size()
                    + "}";
        }

        String className =
                argument.getClass()
                        .getSimpleName();

        /*
         * Redact potentially sensitive argument types.
         */
        if (isSensitive(className)) {

            return className
                    + "{REDACTED}";
        }

        /*
         * Do not call toString() on unknown DTOs.
         */
        return className;
    }

    /*
     * Summarizes the returned value without logging
     * the entire API response.
     */
    private String summarizeResult(
            Object result) {

        if (result == null) {
            return "null";
        }

        if (result
                instanceof Collection<?> collection) {

            return result.getClass()
                    .getSimpleName()
                    + "{size="
                    + collection.size()
                    + "}";
        }

        if (result
                instanceof Map<?, ?> map) {

            return "Map{size="
                    + map.size()
                    + "}";
        }

        return result.getClass()
                .getSimpleName();
    }

    /*
     * Identifies class names that may contain
     * credentials or payment information.
     */
    private boolean isSensitive(
            String className) {

        if (className == null) {
            return false;
        }

        String normalizedName =
                className.toLowerCase();

        return normalizedName.contains("password")
                || normalizedName.contains("login")
                || normalizedName.contains("token")
                || normalizedName.contains("credential")
                || normalizedName.contains("signature")
                || normalizedName.contains("payment");
    }

    /*
     * Prevents multiline log injection and limits
     * exceptionally long messages.
     */
    private String sanitizeText(
            String message) {

        if (message == null) {
            return "null";
        }

        String sanitized =
                message.replace(
                                "\r",
                                "\\r"
                        )
                        .replace(
                                "\n",
                                "\\n"
                        );

        if (sanitized.length()
                > MAX_MESSAGE_LENGTH) {

            return sanitized.substring(
                    0,
                    MAX_MESSAGE_LENGTH
            ) + "...[TRUNCATED]";
        }

        return sanitized;
    }
}