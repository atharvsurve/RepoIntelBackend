package com.turfmanagement.turf_service.config;

import java.util.List;

import org.springframework.context.annotation.Bean;

import org.springframework.context.annotation.Configuration;

import io.swagger.v3.oas.models.Components;

import io.swagger.v3.oas.models.OpenAPI;

import io.swagger.v3.oas.models.info.Info;

import io.swagger.v3.oas.models.security.SecurityScheme;

import io.swagger.v3.oas.models.servers.Server;

@Configuration

public class OpenApiConfig {

    private static final String SECURITY_SCHEME_NAME = "Bearer Authentication";

    @Bean

    public OpenAPI customerServiceOpenAPI() {

        return new OpenAPI().servers(List.of(new Server().url("/")))

                .info(new Info().title("Turf Service API")

                        .description("Turf Services for making slots and adding turfs by the user "))

                .components(new Components().addSecuritySchemes(SECURITY_SCHEME_NAME,

                        new SecurityScheme().name(SECURITY_SCHEME_NAME).type(SecurityScheme.Type.HTTP).scheme("bearer")

                                .bearerFormat("JWT")));

    }

}
