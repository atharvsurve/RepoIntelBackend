package com.turfmanagement.gateway.security;

import java.time.LocalDateTime;
import java.time.ZoneId;

import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.web.server.authorization.ServerAccessDeniedHandler;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;

import reactor.core.publisher.Mono;
import tools.jackson.databind.json.JsonMapper;

@Component
public class CustomAccessDeniedHandler implements ServerAccessDeniedHandler {

	private final JsonMapper jsonMapper;

	public CustomAccessDeniedHandler(JsonMapper jsonMapper) {

		this.jsonMapper = jsonMapper;
	}

	@Override
	public Mono<Void> handle(ServerWebExchange exchange, AccessDeniedException exception) {

		GatewayErrorResponse errorResponse = GatewayErrorResponse.builder().timestamp(LocalDateTime.now(ZoneId.of("Asia/Kolkata")))
				.status(HttpStatus.FORBIDDEN.value()).error(HttpStatus.FORBIDDEN.getReasonPhrase())
				.message("You do not have permission " + "to access this resource")
				.path(exchange.getRequest().getPath().value()).build();

		exchange.getResponse().setStatusCode(HttpStatus.FORBIDDEN);

		exchange.getResponse().getHeaders().setContentType(MediaType.APPLICATION_JSON);

		byte[] responseBytes = jsonMapper.writeValueAsBytes(errorResponse);

		DataBuffer dataBuffer = exchange.getResponse().bufferFactory().wrap(responseBytes);

		return exchange.getResponse().writeWith(Mono.just(dataBuffer));
	}
}