package com.turfmanagement.gateway.config;

import java.util.List;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.annotation.web.reactive.EnableWebFluxSecurity;
import org.springframework.security.config.web.server.ServerHttpSecurity;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.server.resource.authentication.ReactiveJwtAuthenticationConverter;
import org.springframework.security.web.server.SecurityWebFilterChain;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.reactive.UrlBasedCorsConfigurationSource;

import com.turfmanagement.gateway.security.CustomAccessDeniedHandler;
import com.turfmanagement.gateway.security.CustomAuthenticationEntryPoint;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;

@Configuration
@EnableWebFluxSecurity
@RequiredArgsConstructor
public class SecurityConfig {

    private final CustomAuthenticationEntryPoint
            customAuthenticationEntryPoint;

    private final CustomAccessDeniedHandler
            customAccessDeniedHandler;

    @Bean
    public SecurityWebFilterChain securityWebFilterChain(
            ServerHttpSecurity http) {

        return http
                .csrf(ServerHttpSecurity.CsrfSpec::disable)

                .cors(cors ->
                        cors.configurationSource(
                                corsConfigurationSource()
                        )
                )

                .authorizeExchange(authorize -> authorize

                        /*
                         * CORS preflight requests.
                         */
                        .pathMatchers(
                                HttpMethod.OPTIONS,
                                "/**"
                        )
                        .permitAll()

                        /*
                         * Public actuator endpoints.
                         */
                        .pathMatchers(
                                "/actuator/health",
                                "/actuator/info",
                                "/error"
                        )
                        .permitAll()

                        /*
                         * Public Customer Service endpoints.
                         */
                        .pathMatchers(
                                HttpMethod.POST,
                                "/api/customers/register",
                                "/api/customers/login"
                        )
                        .permitAll()
                                .pathMatchers(

                                        "/swagger-ui.html",

                                        "/swagger-ui/**",

                                        "/webjars/**",

                                        "/v3/api-docs",

                                        "/v3/api-docs/**",

                                        "/customer-service/v3/api-docs",

                                        "/customer-service/v3/api-docs/**",

                                        "/turf-service/v3/api-docs",

                                        "/turf-service/v3/api-docs/**",

                                        "/booking-service/v3/api-docs",

                                        "/booking-service/v3/api-docs/**",

                                        "/payment-service/v3/api-docs",

                                        "/payment-service/v3/api-docs/**"

                                )

                                .permitAll()
                        /*
                         * Internal endpoints must never be exposed
                         * through the API Gateway.
                         */
                        .pathMatchers(
                                "/api/customers/internal/**",
                                "/api/bookings/internal/**",
                                "/api/payments/internal/**",
                                "/api/turfs/internal/**"
                        )
                        .denyAll()

                        /*
                         * ==================================================
                         * CUSTOMER SERVICE
                         * ==================================================
                         */

                        /*
                         * The authenticated user can view/update
                         * the authenticated user's own profile.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/customers/me"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        .pathMatchers(
                                HttpMethod.PUT,
                                "/api/customers/me",
                                "/api/customers/me/password"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        /*
                         * Customer administration.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/customers",
                                "/api/customers/*"
                        )
                        .hasRole("ADMIN")

                        .pathMatchers(
                                HttpMethod.PUT,
                                "/api/customers/*"
                        )
                        .hasRole("ADMIN")

                        .pathMatchers(
                                HttpMethod.DELETE,
                                "/api/customers/*"
                        )
                        .hasRole("ADMIN")

                                /*
                                 * ==================================================
                                 * TURF SERVICE
                                 * ==================================================
                                 */

/*
 * Create a Turf.
 *
 * OWNER can create a Turf.
 * ADMIN can create a Turf for administrative purposes.
 */
                                .pathMatchers(
                                        HttpMethod.POST,
                                        "/api/turfs"
                                )
                                .hasAnyRole(
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Create one slot manually.
 *
 * The Turf Service must verify that an OWNER owns
 * the selected Turf.
 */
                                .pathMatchers(
                                        HttpMethod.POST,
                                        "/api/turfs/*/slots"
                                )
                                .hasAnyRole(
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Generate all slots for a Turf and date.
 *
 * The Turf Service must verify ownership.
 */
                                .pathMatchers(
                                        HttpMethod.POST,
                                        "/api/turfs/*/slots/generate"
                                )
                                .hasAnyRole(
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Update a Turf.
 *
 * OWNER may update only an owned Turf.
 * ADMIN may update any Turf.
 */
                                .pathMatchers(
                                        HttpMethod.PUT,
                                        "/api/turfs/*"
                                )
                                .hasAnyRole(
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Delete or deactivate a Turf.
 *
 * OWNER may delete only an owned Turf.
 * ADMIN may delete any Turf.
 */
                                .pathMatchers(
                                        HttpMethod.DELETE,
                                        "/api/turfs/*"
                                )
                                .hasAnyRole(
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Search by location.
 *
 * Keep this specific matcher before
 * the generic /api/turfs/* matcher.
 */
                                .pathMatchers(
                                        HttpMethod.GET,
                                        "/api/turfs/search"
                                )
                                .permitAll()

/*
 * Get all Turfs.
 */
                                .pathMatchers(
                                        HttpMethod.GET,
                                        "/api/turfs"
                                ).permitAll()

/*
 * Get available slots for a Turf and date.
 */
                                .pathMatchers(
                                        HttpMethod.GET,
                                        "/api/turfs/*/slots"
                                ).permitAll()

/*
 * Get a generated slot using its slot number.
 */
                                .pathMatchers(
                                        HttpMethod.GET,
                                        "/api/turfs/*/slots/number/*"
                                )
                                .hasAnyRole(
                                        "CUSTOMER",
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Get a slot using its database ID.
 */
                                .pathMatchers(
                                        HttpMethod.GET,
                                        "/api/turfs/slots/*"
                                )
                                .hasAnyRole(
                                        "CUSTOMER",
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Get one Turf by ID.
 *
 * This must appear after all specific nested routes.
 */
                                .pathMatchers(
                                        HttpMethod.GET,
                                        "/api/turfs/*"
                                )
                                .hasAnyRole(
                                        "CUSTOMER",
                                        "OWNER",
                                        "ADMIN"
                                )

/*
 * Reject any Turf endpoint that was not
 * explicitly listed above.
 *
 * denyAll is safer than authenticated because
 * a newly added Turf endpoint will not accidentally
 * become available to every authenticated user.
 */
                                .pathMatchers("/api/turfs/**")
                                .denyAll()

                        /*
                         * ==================================================
                         * BOOKING SERVICE
                         * ==================================================
                         */

                        /*
                         * Admin can view every booking.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/bookings/admin/all"
                        )
                        .hasRole("ADMIN")

                        /*
                         * Owners and admins can view bookings associated
                         * with a Turf.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/bookings/turf/*"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        /*
                         * Customer/owner creates a booking.
                         * Customer ID comes from the verified JWT.
                         */
                        .pathMatchers(
                                HttpMethod.POST,
                                "/api/bookings"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER"
                        )
                                .pathMatchers(
                                        HttpMethod.DELETE,
                                        "/api/bookings/{id}/cancel"
                                )
                                .hasAnyRole(
                                        "ADMIN"
                                )


                                /*
                         * View the logged-in user's bookings.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/bookings/my"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER"
                        )

                        /*
                         * Get one booking.
                         *
                         * Booking Service must perform the final
                         * ownership check using X-Customer-Id.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/bookings/*"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        /*
                         * Cancel one booking.
                         *
                         * Booking Service must verify that a customer
                         * owns the booking.
                         */
                        .pathMatchers(
                                HttpMethod.PUT,
                                "/api/bookings/*/cancel"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        /*
                         * Any remaining Booking endpoint
                         * needs authentication.
                         */
                        .pathMatchers("/api/bookings/**")
                        .authenticated()

                        /*
                         * ==================================================
                         * PAYMENT SERVICE
                         * ==================================================
                         */

                        /*
                         * Create a Razorpay order.
                         */
                        .pathMatchers(
                                HttpMethod.POST,
                                "/api/payments"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER"
                        )

                        /*
                         * Verify a payment after Razorpay Checkout.
                         */
                        .pathMatchers(
                                HttpMethod.POST,
                                "/api/payments/verify"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER"
                        )

                        /*
                         * Report an actual failed payment.
                         */
                        .pathMatchers(
                                HttpMethod.POST,
                                "/api/payments/*/failed"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER"
                        )

                        /*
                         * Keep the specific booking lookup before
                         * the generic payment-ID lookup.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/payments/booking/*"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        /*
                         * Get payment by payment ID.
                         *
                         * The Payment Service should perform
                         * ownership validation.
                         */
                        .pathMatchers(
                                HttpMethod.GET,
                                "/api/payments/*"
                        )
                        .hasAnyRole(
                                "CUSTOMER",
                                "OWNER",
                                "ADMIN"
                        )

                        /*
                         * Any remaining Payment endpoint
                         * needs authentication.
                         */
                        .pathMatchers("/api/payments/**")
                        .authenticated()

                        /*
                         * Everything not explicitly listed
                         * requires authentication.
                         */
                        .anyExchange()
                        .authenticated()
                )

                .exceptionHandling(exception ->
                        exception
                                .authenticationEntryPoint(
                                        customAuthenticationEntryPoint
                                )
                                .accessDeniedHandler(
                                        customAccessDeniedHandler
                                )
                )

                .oauth2ResourceServer(oauth2 ->
                        oauth2
                                .authenticationEntryPoint(
                                        customAuthenticationEntryPoint
                                )
                                .accessDeniedHandler(
                                        customAccessDeniedHandler
                                )
                                .jwt(jwt ->
                                        jwt.jwtAuthenticationConverter(
                                                jwtAuthenticationConverter()
                                        )
                                )
                )

                .build();
    }

    @Bean
    public UrlBasedCorsConfigurationSource
    corsConfigurationSource() {

        CorsConfiguration configuration =
                new CorsConfiguration();

        configuration.setAllowedOrigins(
                List.of(
                        "http://localhost:4200",
                        "http://127.0.0.1:4200",
                        "http://localhost:63342",
                        "http://127.0.0.1:63342"
                )
        );


        configuration.setAllowedMethods(
                List.of(
                        "GET",
                        "POST",
                        "PUT",
                        "DELETE",
                        "PATCH",
                        "OPTIONS"
                )
        );

        configuration.setAllowedHeaders(
                List.of("*")
        );

        configuration.setExposedHeaders(
                List.of("Authorization")
        );

        configuration.setAllowCredentials(true);
        configuration.setMaxAge(3600L);

        UrlBasedCorsConfigurationSource source =
                new UrlBasedCorsConfigurationSource();

        source.registerCorsConfiguration(
                "/**",
                configuration
        );

        return source;
    }

    @Bean
    public ReactiveJwtAuthenticationConverter
    jwtAuthenticationConverter() {

        ReactiveJwtAuthenticationConverter converter =
                new ReactiveJwtAuthenticationConverter();

        converter.setJwtGrantedAuthoritiesConverter(jwt -> {

            List<String> roles =
                    jwt.getClaimAsStringList("roles");

            if (roles == null) {
                return Flux.empty();
            }

            return Flux.fromIterable(roles)

                    /*
                     * Supports both:
                     * CUSTOMER
                     * ROLE_CUSTOMER
                     */
                    .map(role ->
                            role.startsWith("ROLE_")
                                    ? role
                                    : "ROLE_" + role
                    )

                    .map(SimpleGrantedAuthority::new);
        });

        return converter;
    }
}