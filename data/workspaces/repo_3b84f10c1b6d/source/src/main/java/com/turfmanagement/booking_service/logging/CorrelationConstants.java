package com.turfmanagement.booking_service.logging;
public final class CorrelationConstants {

    public static final String HEADER_NAME =
            "X-Correlation-Id";

    public static final String MDC_KEY =
            "correlationId";

    private CorrelationConstants() {
    }
}
