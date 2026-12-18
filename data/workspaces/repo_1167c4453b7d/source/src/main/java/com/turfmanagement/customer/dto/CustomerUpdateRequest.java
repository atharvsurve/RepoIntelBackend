package com.turfmanagement.customer.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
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
@Schema(description = "Customer profile update request")
public class CustomerUpdateRequest {

    @NotBlank(message = "Email is required")
    @Email(message = "Enter a valid email address")
    @Size(
        max = 100,
        message = "Email cannot exceed 100 characters"
    )
    @Schema(
        description = "New email address",
        example = "name.updated@example.com"
    )
    private String email;

    @NotBlank(message = "Contact number is required")
    @Pattern(
        regexp = "^[6-9][0-9]{9}$",
        message = "Contact number must be a valid 10-digit Indian mobile number"
    )
    @Schema(
        description = "New contact number",
        example = "9876543210",
        pattern = "^[6-9][0-9]{9}$"
    )
    private String contactNumber;
}