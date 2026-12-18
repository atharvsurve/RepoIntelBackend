package com.turfmanagement.payment.logging;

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

import com.turfmanagement.payment.dto.request.CreatePaymentRequest;
import com.turfmanagement.payment.dto.request.UpdateBookingStatusRequest;
import com.turfmanagement.payment.dto.request.VerifyPaymentRequest;

@Aspect
@Component
public class LoggingAspect {

    private static final Logger log =
            LoggerFactory.getLogger(LoggingAspect.class);

    private static final String SERVICE_NAME =
            "PAYMENT-SERVICE";

    private static final int MAX_MESSAGE_LENGTH =
            500;

    @Before(
            "execution(public * "
                    + "com.turfmanagement.payment"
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

    @AfterReturning(
            pointcut =
                    "execution(public * "
                            + "com.turfmanagement.payment"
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

    @Before(
            "execution(public * "
                    + "com.turfmanagement.payment"
                    + ".service..*(..))"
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

    @AfterReturning(
            pointcut =
                    "execution(public * "
                            + "com.turfmanagement.payment"
                            + ".service..*(..))",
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

    @AfterThrowing(
            pointcut =
                    "execution(public * "
                            + "com.turfmanagement.payment"
                            + ".service..*(..))",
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

    private String sanitizeArgument(
            Object argument) {

        if (argument == null) {
            return "null";
        }

        if (argument instanceof Number
                || argument instanceof Boolean
                || argument instanceof Enum<?>) {

            return String.valueOf(argument);
        }

        if (argument
                instanceof CreatePaymentRequest request) {

            return "CreatePaymentRequest{"
                    + "bookingId="
                    + request.getBookingId()
                    + "}";
        }

        if (argument
                instanceof VerifyPaymentRequest request) {

            return "VerifyPaymentRequest{"
                    + "orderIdPresent="
                    + isPresent(
                    request.getRazorpayOrderId()
            )
                    + ", paymentIdPresent="
                    + isPresent(
                    request.getRazorpayPaymentId()
            )
                    + ", signaturePresent="
                    + isPresent(
                    request.getRazorpaySignature()
            )
                    + "}";
        }

        if (argument
                instanceof UpdateBookingStatusRequest request) {

            return "UpdateBookingStatusRequest{"
                    + "status="
                    + request.getStatus()
                    + "}";
        }

        if (argument
                instanceof Collection<?> collection) {

            return argument.getClass()
                    .getSimpleName()
                    + "{size="
                    + collection.size()
                    + "}";
        }

        if (argument
                instanceof Map<?, ?> map) {

            return "Map{size="
                    + map.size()
                    + "}";
        }

        String className =
                argument.getClass()
                        .getSimpleName();

        if (isSensitive(className)) {

            return className
                    + "{REDACTED}";
        }

        return className;
    }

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

    private boolean isPresent(
            String value) {

        return value != null
                && !value.isBlank();
    }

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
                || normalizedName.contains("secret")
                || normalizedName.contains("authorization");
    }

    private String sanitizeText(
            String message) {

        if (message == null) {
            return "null";
        }

        String sanitized =
                message.replace("\r", "\\r")
                        .replace("\n", "\\n");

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