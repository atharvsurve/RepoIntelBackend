package com.turfmanagement.gateway.filter;

import java.util.List;

import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;

import reactor.core.publisher.Mono;

@Component
public class UserIdentityHeaderFilter
        implements GlobalFilter, Ordered {

    private static final String CUSTOMER_ID_HEADER =
            "X-Customer-Id";

    private static final String USERNAME_HEADER =
            "X-Username";

    private static final String EMAIL_HEADER =
            "X-User-Email";

    private static final String ROLES_HEADER =
            "X-User-Roles";

    @Override
    public Mono<Void> filter(
            ServerWebExchange exchange,
            GatewayFilterChain chain) {

        /*
         * Remove identity headers sent by the client.
         * This prevents someone from sending a fake
         * X-Customer-Id header.
         */
        ServerWebExchange cleanedExchange =
                exchange.mutate()
                        .request(request ->
                                request.headers(headers -> {
                                    headers.remove(
                                            CUSTOMER_ID_HEADER
                                    );

                                    headers.remove(
                                            USERNAME_HEADER
                                    );

                                    headers.remove(
                                            EMAIL_HEADER
                                    );

                                    headers.remove(
                                            ROLES_HEADER
                                    );
                                })
                        )
                        .build();

        /*
         * Spring Security has already authenticated
         * and validated the JWT at the Gateway.
         */
        return cleanedExchange
                .getPrincipal()
                .flatMap(principal -> {

                    /*
                     * Public requests such as login and
                     * registration do not have a JWT principal.
                     */
                    if (!(principal
                            instanceof JwtAuthenticationToken jwtAuth)) {

                        return chain.filter(cleanedExchange);
                    }

                    /*
                     * Read claims from the verified JWT.
                     */
                    Number customerId =
                            jwtAuth.getToken()
                                    .getClaim("customerId");

                    String username =
                            jwtAuth.getToken()
                                    .getClaimAsString("username");

                    String email =
                            jwtAuth.getToken()
                                    .getClaimAsString("email");

                    List<String> roles =
                            jwtAuth.getToken()
                                    .getClaimAsStringList("roles");

                    String rolesHeader =
                            roles == null
                                    ? ""
                                    : String.join(",", roles);

                    /*
                     * Create the request that will be forwarded
                     * to Booking, Payment, Turf, or Customer Service.
                     */
                    ServerWebExchange updatedExchange =
                            cleanedExchange.mutate()
                                    .request(request ->
                                            request.headers(headers -> {

                                                if (customerId != null) {
                                                    headers.set(
                                                            CUSTOMER_ID_HEADER,
                                                            customerId.toString()
                                                    );
                                                }

                                                if (username != null
                                                        && !username.isBlank()) {

                                                    headers.set(
                                                            USERNAME_HEADER,
                                                            username
                                                    );
                                                }

                                                if (email != null
                                                        && !email.isBlank()) {

                                                    headers.set(
                                                            EMAIL_HEADER,
                                                            email
                                                    );
                                                }

                                                if (!rolesHeader.isBlank()) {
                                                    headers.set(
                                                            ROLES_HEADER,
                                                            rolesHeader
                                                    );
                                                }
                                            })
                                    )
                                    .build();

                    return chain.filter(updatedExchange);
                })

                /*
                 * This handles public routes that do not have
                 * an authenticated principal.
                 */
                .switchIfEmpty(
                        chain.filter(cleanedExchange)
                );
    }

    @Override
    public int getOrder() {

        /*
         * Run before the Gateway forwards the request
         * to the downstream microservice.
         */
        return 0;
    }
}