package com.turfmanagement.gateway.security;

import java.time.LocalDateTime;
import java.time.ZoneId;

import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.web.server.ServerAuthenticationEntryPoint;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;

import reactor.core.publisher.Mono;
import tools.jackson.databind.json.JsonMapper;

@Component
public class CustomAuthenticationEntryPoint implements ServerAuthenticationEntryPoint {

	private final JsonMapper jsonMapper;

	public CustomAuthenticationEntryPoint(JsonMapper jsonMapper) {

		this.jsonMapper = jsonMapper;
	}

	@Override
	public Mono<Void> commence(ServerWebExchange exchange, AuthenticationException exception) {

		GatewayErrorResponse errorResponse = GatewayErrorResponse.builder().timestamp(LocalDateTime.now(ZoneId.of("Asia/Kolkata")))
				.status(HttpStatus.UNAUTHORIZED.value()).error(HttpStatus.UNAUTHORIZED.getReasonPhrase())
				.message("Authentication is required to access this resource")
				.path(exchange.getRequest().getPath().value()).build();

		return writeResponse(exchange, HttpStatus.UNAUTHORIZED, errorResponse);
	}

	private Mono<Void> writeResponse(ServerWebExchange exchange, HttpStatus status,
			GatewayErrorResponse errorResponse) {

		exchange.getResponse().setStatusCode(status);

		exchange.getResponse().getHeaders().setContentType(MediaType.APPLICATION_JSON);

		byte[] responseBytes = jsonMapper.writeValueAsBytes(errorResponse);

		DataBuffer dataBuffer = exchange.getResponse().bufferFactory().wrap(responseBytes);

		return exchange.getResponse().writeWith(Mono.just(dataBuffer));
	}
}