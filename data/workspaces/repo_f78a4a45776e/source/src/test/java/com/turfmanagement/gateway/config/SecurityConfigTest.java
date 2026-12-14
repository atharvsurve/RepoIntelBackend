package com.turfmanagement.gateway.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;

import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.authentication.AbstractAuthenticationToken;
import org.springframework.security.oauth2.server.resource.authentication.ReactiveJwtAuthenticationConverter;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.reactive.UrlBasedCorsConfigurationSource;

import com.turfmanagement.gateway.security.CustomAccessDeniedHandler;
import com.turfmanagement.gateway.security.CustomAuthenticationEntryPoint;

import reactor.core.publisher.Flux;

class SecurityConfigTest {

    private SecurityConfig securityConfig;

    @BeforeEach
    void setUp() {
        CustomAuthenticationEntryPoint authenticationEntryPoint =
                mock(CustomAuthenticationEntryPoint.class);

        CustomAccessDeniedHandler accessDeniedHandler =
                mock(CustomAccessDeniedHandler.class);

        securityConfig = new SecurityConfig(
                authenticationEntryPoint,
                accessDeniedHandler
        );
    }

    @Nested
    @DisplayName("JWT authority conversion")
    class JwtAuthorityConversionTests {

        @Test
        @DisplayName("should add ROLE_ prefix to an unprefixed CUSTOMER role")
        void shouldPrefixCustomerRole() {
            Jwt jwt = createJwt(List.of("CUSTOMER"));

            List<String> authorities = convertAuthorities(jwt);

            assertThat(authorities)
                    .containsExactly("ROLE_CUSTOMER");
        }

        @Test
        @DisplayName("should preserve an already-prefixed ADMIN role")
        void shouldPreservePrefixedAdminRole() {
            Jwt jwt = createJwt(List.of("ROLE_ADMIN"));

            List<String> authorities = convertAuthorities(jwt);

            assertThat(authorities)
                    .containsExactly("ROLE_ADMIN");
        }

        @Test
        @DisplayName("should convert multiple roles in claim order")
        void shouldConvertMultipleRoles() {
            Jwt jwt = createJwt(
                    List.of("CUSTOMER", "ROLE_OWNER", "ADMIN")
            );

            List<String> authorities = convertAuthorities(jwt);

            assertThat(authorities)
                    .containsExactly(
                            "ROLE_CUSTOMER",
                            "ROLE_OWNER",
                            "ROLE_ADMIN"
                    );
        }

        @Test
        @DisplayName("should return no authorities when roles claim is absent")
        void shouldReturnEmptyAuthoritiesWhenRolesAreMissing() {
            Jwt jwt = createJwtWithoutRoles();

            List<String> authorities = convertAuthorities(jwt);

            assertThat(authorities).isEmpty();
        }

        @Test
        @DisplayName("should keep JWT subject as authentication name")
        void shouldUseJwtSubjectAsAuthenticationName() {
            ReactiveJwtAuthenticationConverter converter =
                    securityConfig.jwtAuthenticationConverter();

            AbstractAuthenticationToken authentication =
                    converter.convert(createJwt(List.of("CUSTOMER")))
                            .block();

            assertThat(authentication).isNotNull();
            assertThat(authentication.getName())
                    .isEqualTo("testcustomer51");
        }
    }

    @Nested
    @DisplayName("CORS configuration")
    class CorsConfigurationTests {

        @Test
        @DisplayName("should allow the configured IntelliJ development origins")
        void shouldAllowConfiguredOrigins() {
            CorsConfiguration configuration = getCorsConfiguration();

            assertThat(configuration.getAllowedOrigins())
                    .containsExactly(
                            "http://localhost:63342",
                            "http://127.0.0.1:63342"
                    );
        }

        @Test
        @DisplayName("should allow the configured HTTP methods")
        void shouldAllowConfiguredMethods() {
            CorsConfiguration configuration = getCorsConfiguration();

            assertThat(configuration.getAllowedMethods())
                    .containsExactly(
                            "GET",
                            "POST",
                            "PUT",
                            "DELETE",
                            "PATCH",
                            "OPTIONS"
                    );
        }

        @Test
        @DisplayName("should allow all request headers")
        void shouldAllowAllHeaders() {
            CorsConfiguration configuration = getCorsConfiguration();

            assertThat(configuration.getAllowedHeaders())
                    .containsExactly("*");
        }

        @Test
        @DisplayName("should expose Authorization response header")
        void shouldExposeAuthorizationHeader() {
            CorsConfiguration configuration = getCorsConfiguration();

            assertThat(configuration.getExposedHeaders())
                    .containsExactly(HttpHeaders.AUTHORIZATION);
        }

        @Test
        @DisplayName("should allow credentials and cache preflight for one hour")
        void shouldAllowCredentialsAndSetMaxAge() {
            CorsConfiguration configuration = getCorsConfiguration();

            assertThat(configuration.getAllowCredentials()).isTrue();
            assertThat(configuration.getMaxAge()).isEqualTo(3600L);
        }
    }

    private List<String> convertAuthorities(Jwt jwt) {
        ReactiveJwtAuthenticationConverter converter =
                securityConfig.jwtAuthenticationConverter();

        AbstractAuthenticationToken authentication =
                converter.convert(jwt).block();

        assertThat(authentication).isNotNull();

        return Flux.fromIterable(authentication.getAuthorities())
                .map(GrantedAuthority::getAuthority)
                .collectList()
                .block();
    }

    private CorsConfiguration getCorsConfiguration() {

        UrlBasedCorsConfigurationSource source =
                securityConfig.corsConfigurationSource();

        MockServerWebExchange exchange =
                MockServerWebExchange.from(
                        MockServerHttpRequest
                                .options(
                                        "/api/customers/register"
                                )
                                .header(
                                        HttpHeaders.ORIGIN,
                                        "http://localhost:63342"
                                )
                                .header(
                                        HttpHeaders.ACCESS_CONTROL_REQUEST_METHOD,
                                        HttpMethod.POST.name()
                                )
                                .build()
                );

        CorsConfiguration configuration =
                source.getCorsConfiguration(
                        exchange
                );

        assertThat(configuration)
                .isNotNull();

        return configuration;
    }


    private Jwt createJwt(List<String> roles) {
        return new Jwt(
                "test-token",
                Instant.now().minusSeconds(5),
                Instant.now().plusSeconds(3600),
                Map.of("alg", "HS256"),
                Map.of(
                        "sub", "testcustomer51",
                        "customerId", 5L,
                        "roles", roles
                )
        );
    }

    private Jwt createJwtWithoutRoles() {
        return new Jwt(
                "test-token",
                Instant.now().minusSeconds(5),
                Instant.now().plusSeconds(3600),
                Map.of("alg", "HS256"),
                Map.of(
                        "sub", "testcustomer51",
                        "customerId", 5L
                )
        );
    }
}
