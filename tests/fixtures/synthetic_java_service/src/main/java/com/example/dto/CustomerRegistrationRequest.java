package com.example.dto;

public class CustomerRegistrationRequest {
    @Schema(description = "Unique username")
    private String username;

    @Schema(description = "Email address")
    private String email;

    @Schema(description = "Raw password")
    private String password;

    @Schema(description = "Customer role")
    private String role;

    public String getUsername() {
        return username;
    }

    public String getEmail() {
        return email;
    }

    public String getPassword() {
        return password;
    }

    public String getRole() {
        return role;
    }
}
