package com.turfmanagement.gateway.filter;

import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;

import reactor.core.publisher.Mono;

@Component
public class CorrelationIdFilter
        implements GlobalFilter, Ordered {

    public static final String HEADER_NAME =
            "X-Correlation-Id";

    private static final Logger log =
            LoggerFactory.getLogger(
                    CorrelationIdFilter.class
            );

    @Override
    public Mono<Void> filter(
            ServerWebExchange exchange,
            GatewayFilterChain chain) {

        String correlationId =
                exchange.getRequest()
                        .getHeaders()
                        .getFirst(HEADER_NAME);

        if (correlationId == null
                || correlationId.isBlank()
                || correlationId.length() > 100) {

            correlationId =
                    UUID.randomUUID().toString();
        }

        String finalCorrelationId =
                correlationId;

        long startTime =
                System.nanoTime();

        ServerWebExchange updatedExchange =
                exchange.mutate()
                        .request(request ->
                                request.headers(headers ->
                                        headers.set(
                                                HEADER_NAME,
                                                finalCorrelationId
                                        )
                                )
                        )
                        .build();

        updatedExchange.getResponse()
                .getHeaders()
                .set(
                        HEADER_NAME,
                        finalCorrelationId
                );

        log.info(
                "REQUEST_START correlationId={} method={} path={}",
                finalCorrelationId,
                updatedExchange.getRequest().getMethod(),
                updatedExchange.getRequest()
                        .getURI()
                        .getPath()
        );

        return chain.filter(updatedExchange)
                .doFinally(signalType -> {

                    long duration =
                            (
                                    System.nanoTime()
                                            - startTime
                            ) / 1_000_000;

                    log.info(
                            "REQUEST_END correlationId={} "
                                    + "method={} path={} status={} "
                                    + "durationMs={}",
                            finalCorrelationId,
                            updatedExchange
                                    .getRequest()
                                    .getMethod(),
                            updatedExchange
                                    .getRequest()
                                    .getURI()
                                    .getPath(),
                            updatedExchange
                                    .getResponse()
                                    .getStatusCode(),
                            duration
                    );
                });
    }

    @Override
    public int getOrder() {
        return Ordered.HIGHEST_PRECEDENCE;
    }
}