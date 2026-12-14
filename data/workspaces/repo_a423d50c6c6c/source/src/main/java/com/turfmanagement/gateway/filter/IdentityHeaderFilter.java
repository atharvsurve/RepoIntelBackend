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
public class IdentityHeaderFilter implements GlobalFilter, Ordered {

	public static final String CUSTOMER_ID_HEADER = "X-Customer-Id";

	public static final String USERNAME_HEADER = "X-Username";

	public static final String USER_ROLE_HEADER = "X-User-Role";

	@Override
	public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {

		ServerWebExchange sanitizedExchange = exchange.mutate().request(request -> request.headers(headers -> {
			headers.remove(CUSTOMER_ID_HEADER);
			headers.remove(USERNAME_HEADER);
			headers.remove(USER_ROLE_HEADER);
		})).build();

		return sanitizedExchange.getPrincipal().flatMap(principal -> {

			if (!(principal instanceof JwtAuthenticationToken jwtAuth)) {

				return chain.filter(sanitizedExchange);
			}

			Number customerId = jwtAuth.getToken().getClaim("customerId");

			String username = jwtAuth.getToken().getSubject();

			List<String> roles = jwtAuth.getToken().getClaimAsStringList("roles");

			String role = extractPrimaryRole(roles);

			ServerWebExchange trustedExchange = sanitizedExchange.mutate()
					.request(request -> request.headers(headers -> {

						if (customerId != null) {
							headers.set(CUSTOMER_ID_HEADER, customerId.toString());
						}

						if (username != null && !username.isBlank()) {

							headers.set(USERNAME_HEADER, username);
						}

						if (role != null) {
							headers.set(USER_ROLE_HEADER, role);
						}
					})).build();

			return chain.filter(trustedExchange);
		}).switchIfEmpty(chain.filter(sanitizedExchange));
	}

	private String extractPrimaryRole(List<String> roles) {

		if (roles == null || roles.isEmpty()) {
			return null;
		}

		String role = roles.get(0);

		if (role == null || role.isBlank()) {
			return null;
		}

		if (role.startsWith("ROLE_")) {
			return role.substring("ROLE_".length());
		}

		return role;
	}

	@Override
	public int getOrder() {

		return 0;
	}
}