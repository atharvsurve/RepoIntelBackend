package com.turfmanagement.customer.dto;

import com.turfmanagement.customer.enums.Role;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

@Getter
@Setter
@Builder
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "Response returned after successful customer login")
public class CustomerLoginResponse {

    @Schema(
        description = "Login result message",
        example = "Login successful"
    )
    private String message;

    @Schema(
        description = "Customer ID",
        example = "1",
        accessMode = Schema.AccessMode.READ_ONLY
    )
    private Long id;

    @Schema(
        description = "Customer username",
        example = "name"
    )
    private String username;

    @Schema(
        description = "Customer email",
        example = "name@example.com"
    )
    private String email;

    @Schema(
        description = "Customer contact number",
        example = "9876543210"
    )
    private String contactNumber;

    @Schema(
        description = "Customer role",
        example = "CUSTOMER"
    )
    private Role role;
    
    @Schema(description = "Signed JSON Web Token", accessMode = Schema.AccessMode.READ_ONLY)
    private String accessToken;
    
    @Schema(example = "Bearer")
    private String tokenType;
    
    @Schema(example = "3600")
    private long expiresIn;
}