package com.turfmanagement.gateway.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Date;
import java.util.List;

import javax.crypto.SecretKey;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtException;
import org.springframework.security.oauth2.jwt.ReactiveJwtDecoder;
import org.springframework.test.util.ReflectionTestUtils;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;

class JwtConfigTest {

    private static final String JWT_SECRET =
            "0123456789abcdef0123456789abcdef";

    private static final String DIFFERENT_SECRET =
            "abcdef0123456789abcdef0123456789";

    private JwtConfig jwtConfig;

    @BeforeEach
    void setUp() {
        jwtConfig = new JwtConfig();
        ReflectionTestUtils.setField(
                jwtConfig,
                "jwtSecret",
                JWT_SECRET
        );
    }

    @Nested
    @DisplayName("JWT secret key")
    class JwtSecretKeyTests {

        @Test
        @DisplayName("should create HmacSHA256 key from configured UTF-8 secret")
        void shouldCreateSecretKey() {
            SecretKey secretKey = jwtConfig.jwtSecretKey();

            assertThat(secretKey).isNotNull();
            assertThat(secretKey.getAlgorithm())
                    .isEqualTo("HmacSHA256");
            assertThat(secretKey.getEncoded())
                    .isEqualTo(
                            JWT_SECRET.getBytes(
                                    StandardCharsets.UTF_8
                            )
                    );
        }

        @Test
        @DisplayName("should create a 256-bit key for HS256")
        void shouldCreate256BitKey() {
            SecretKey secretKey = jwtConfig.jwtSecretKey();

            assertThat(secretKey.getEncoded())
                    .hasSize(32);
            assertThat(secretKey.getEncoded().length * 8)
                    .isEqualTo(256);
        }
    }

    @Nested
    @DisplayName("Reactive JWT decoder")
    class ReactiveJwtDecoderTests {

        @Test
        @DisplayName("should decode a valid HS256 token signed with configured secret")
        void shouldDecodeValidToken() throws Exception {
            SecretKey secretKey = jwtConfig.jwtSecretKey();
            ReactiveJwtDecoder decoder =
                    jwtConfig.reactiveJwtDecoder(secretKey);

            String token = createToken(
                    JWT_SECRET,
                    Instant.now().minusSeconds(5),
                    Instant.now().plusSeconds(3600)
            );

            Jwt decodedJwt = decoder.decode(token).block();

            assertThat(decodedJwt).isNotNull();
            assertThat(decodedJwt.getSubject())
                    .isEqualTo("testcustomer51");
            Number customerId =
                    decodedJwt.getClaim("customerId");

            assertThat(customerId)
                    .isNotNull();

            assertThat(customerId.longValue())
                    .isEqualTo(5L);
            assertThat(decodedJwt.getClaimAsStringList("roles"))
                    .containsExactly("CUSTOMER");
            assertThat(decodedJwt.getHeaders().get("alg"))
                    .isEqualTo("HS256");
        }

        @Test
        @DisplayName("should reject a token signed with another secret")
        void shouldRejectTokenSignedWithDifferentSecret()
                throws Exception {
            ReactiveJwtDecoder decoder =
                    jwtConfig.reactiveJwtDecoder(
                            jwtConfig.jwtSecretKey()
                    );

            String token = createToken(
                    DIFFERENT_SECRET,
                    Instant.now().minusSeconds(5),
                    Instant.now().plusSeconds(3600)
            );

            assertThatThrownBy(
                    () -> decoder.decode(token).block()
            ).isInstanceOf(JwtException.class);
        }

        @Test
        @DisplayName("should reject an expired token")
        void shouldRejectExpiredToken() throws Exception {
            ReactiveJwtDecoder decoder =
                    jwtConfig.reactiveJwtDecoder(
                            jwtConfig.jwtSecretKey()
                    );

            String token = createToken(
                    JWT_SECRET,
                    Instant.now().minusSeconds(7200),
                    Instant.now().minusSeconds(3600)
            );

            assertThatThrownBy(
                    () -> decoder.decode(token).block()
            ).isInstanceOf(JwtException.class);
        }

        @Test
        @DisplayName("should reject a malformed token")
        void shouldRejectMalformedToken() {
            ReactiveJwtDecoder decoder =
                    jwtConfig.reactiveJwtDecoder(
                            jwtConfig.jwtSecretKey()
                    );

            assertThatThrownBy(
                    () -> decoder.decode("not-a-jwt").block()
            ).isInstanceOf(JwtException.class);
        }
    }

    private String createToken(
            String secret,
            Instant issuedAt,
            Instant expiresAt) throws Exception {

        JWTClaimsSet claims =
                new JWTClaimsSet.Builder()
                        .subject("testcustomer51")
                        .issuer("customer-service")
                        .issueTime(Date.from(issuedAt))
                        .expirationTime(Date.from(expiresAt))
                        .claim("customerId", 5L)
                        .claim("roles", List.of("CUSTOMER"))
                        .build();

        SignedJWT signedJwt =
                new SignedJWT(
                        new JWSHeader(JWSAlgorithm.HS256),
                        claims
                );

        signedJwt.sign(
                new MACSigner(
                        secret.getBytes(StandardCharsets.UTF_8)
                )
        );

        return signedJwt.serialize();
    }
}
