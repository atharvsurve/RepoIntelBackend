package com.turfmanagement.booking_service.logging;

import java.io.IOException;
import java.util.UUID;

import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

@Component
public class RequestCorrelationFilter
        extends OncePerRequestFilter {

    public static final String CORRELATION_ID_HEADER =
            "X-Correlation-Id";

    public static final String CORRELATION_ID_MDC_KEY =
            "correlationId";

    @Override
    protected void doFilterInternal(
            HttpServletRequest request,
            HttpServletResponse response,
            FilterChain filterChain)
            throws ServletException, IOException {

        String correlationId =
                request.getHeader(
                        CORRELATION_ID_HEADER
                );

        if (correlationId == null
                || correlationId.isBlank()) {

            correlationId =
                    UUID.randomUUID()
                            .toString();
        }

        /*
         * Prevent an extremely large or malformed client
         * value from being written directly to logs.
         */
        if (correlationId.length() > 100) {
            correlationId =
                    UUID.randomUUID()
                            .toString();
        }

        MDC.put(
                CORRELATION_ID_MDC_KEY,
                correlationId
        );

        response.setHeader(
                CORRELATION_ID_HEADER,
                correlationId
        );

        try {
            filterChain.doFilter(
                    request,
                    response
            );
        } finally {

            /*
             * The server thread may be reused.
             * Always clear MDC after the request.
             */
            MDC.remove(
                                    CORRELATION_ID_MDC_KEY
            );
        }
  }
}