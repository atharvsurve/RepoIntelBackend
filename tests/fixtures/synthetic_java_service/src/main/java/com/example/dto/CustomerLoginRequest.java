package com.example.dto;

public class CustomerLoginRequest {
    @Schema(description = "Login username")
    private String username;

    public String getUsername() {
        return username;
    }
}
