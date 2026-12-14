package com.example.dto;

public class CustomerResponse {
    @Schema(description = "Customer ID")
    private Long id;

    @Schema(description = "Username")
    private String username;

    @Schema(description = "Email")
    private String email;
}
