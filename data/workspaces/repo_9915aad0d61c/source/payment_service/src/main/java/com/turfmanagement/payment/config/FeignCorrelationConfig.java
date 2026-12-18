package com.turfmanagement.payment.config;

import org.slf4j.MDC;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.turfmanagement.payment.logging.RequestCorrelationFilter;

import feign.RequestInterceptor;

@Configuration
public class FeignCorrelationConfig {

    @Bean
    public RequestInterceptor
    correlationIdRequestInterceptor() {

        return requestTemplate -> {

            String correlationId =
                    MDC.get(
                            RequestCorrelationFilter.MDC_KEY
                    );

            if (correlationId != null
                    && !correlationId.isBlank()) {

                requestTemplate.header(
                        RequestCorrelationFilter.HEADER_NAME,
                        correlationId
                );
            }
        };
    }
}
