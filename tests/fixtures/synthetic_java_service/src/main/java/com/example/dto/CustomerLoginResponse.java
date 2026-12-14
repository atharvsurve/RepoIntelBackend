package com.example.dto;

public class CustomerLoginResponse {
    @Schema(description = "Customer ID")
    private Long id;

    @Schema(description = "Customer username")
    private String username;

    @Schema(description = "Customer role")
    private String role;

    @Schema(description = "Customer email")
    private String email;

    @Schema(description = "Customer contact number")
    private String contactNumber;

    public String getUsername() {
        return username;
    }

    public String getEmail() {
        return email;
    }

    public String getRole() {
        return role;
    }

    public String getContactNumber() {
        return contactNumber;
    }
}
