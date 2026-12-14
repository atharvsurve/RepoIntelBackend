package com.turfmanagement.gateway.config;

import java.util.List;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Contact;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityScheme;
import io.swagger.v3.oas.models.servers.Server;

@Configuration
public class OpenApiConfig {

    private static final String SECURITY_SCHEME_NAME =
            "Bearer Authentication";

    @Bean
    public OpenAPI gatewayOpenAPI() {

        return new OpenAPI()
                .servers(
                        List.of(
                                new Server()
                                        .url("/")
                                        .description(
                                                "API Gateway"
                                        )
                        )
                )
                .info(
                        new Info()
                                .title(
                                        "Turf Management System API"
                                )
                                .description(
                                        """
                                        Central API documentation for the
                                        Turf Management System microservices.

                                        APIs are accessed through the API Gateway.
                                        Protected endpoints require a JWT Bearer token.
                                        """
                                )
                                .version(
                                        "1.0.0"
                                )
                                .contact(
                                        new Contact()
                                                .name(
                                                        "Turf Management Team"
                                                )
                                )
                )
                .components(
                        new Components()
                                .addSecuritySchemes(
                                        SECURITY_SCHEME_NAME,
                                        new SecurityScheme()
                                                .name(
                                                        SECURITY_SCHEME_NAME
                                                )
                                                .type(
                                                        SecurityScheme.Type.HTTP
                                                )
                                                .scheme(
                                                        "bearer"
                                                )
                                                .bearerFormat(
                                                        "JWT"
                                                )
                                )
                );
    }
}