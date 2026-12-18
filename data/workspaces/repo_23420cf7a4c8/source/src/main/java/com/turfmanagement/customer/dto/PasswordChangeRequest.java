package com.turfmanagement.customer.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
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
@Schema(description = "Password change request")
public class PasswordChangeRequest {

    @NotBlank(message = "Current password is required")
    @Schema(
        description = "Customer's current password",
        example = "Password@123",
        format = "password",
        accessMode = Schema.AccessMode.WRITE_ONLY
    )
    private String currentPassword;

    @NotBlank(message = "New password is required")
    @Size(
        min = 8,
        max = 100,
        message = "New password must contain between 8 and 100 characters"
    )
    @Schema(
        description = "New password",
        example = "NewPassword@123",
        format = "password",
        minLength = 8,
        accessMode = Schema.AccessMode.WRITE_ONLY
    )
    private String newPassword;
}