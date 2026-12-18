package com.turfmanagement.customer.service;

import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.oauth2.jose.jws.MacAlgorithm;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.stereotype.Service;

import com.turfmanagement.customer.entity.Customer;

import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class JwtService {

    private final JwtEncoder jwtEncoder;

    @Value("${jwt.issuer}")
    private String jwtIssuer;

    @Value("${jwt.expiration-minutes:60}")
    private long expirationMinutes;

    public String generateToken(Customer customer) {

        Instant now = Instant.now();

        /*
         * The role must match the format used by:
         * hasRole("CUSTOMER")
         *
         * That means the authority must be:
         * ROLE_CUSTOMER
         */
        String role =
                customer.getRole().name();

        if (!role.startsWith("ROLE_")) {
            role = "ROLE_" + role;
        }

        JwtClaimsSet claims =
                JwtClaimsSet.builder()

                        /*
                         * Subject is normally the username or email.
                         */
                        .subject(customer.getUsername())

                        .issuer(jwtIssuer)

                        .issuedAt(now)

                        .expiresAt(
                                now.plus(
                                        expirationMinutes,
                                        ChronoUnit.MINUTES
                                )
                        )

                        /*
                         * Custom claims used by your services.
                         */
                        .claim(
                                "customerId",
                                customer.getId()
                        )

                        .claim(
                                "username",
                                customer.getUsername()
                        )

                        .claim(
                                "email",
                                customer.getEmail()
                        )

                        .claim(
                                "roles",
                                List.of(role)
                        )

                        .build();

        JwsHeader header =
                JwsHeader
                        .with(MacAlgorithm.HS256)
                        .build();

        JwtEncoderParameters parameters =
                JwtEncoderParameters.from(
                        header,
                        claims
                );

        return jwtEncoder
                .encode(parameters)
                .getTokenValue();
    }
}