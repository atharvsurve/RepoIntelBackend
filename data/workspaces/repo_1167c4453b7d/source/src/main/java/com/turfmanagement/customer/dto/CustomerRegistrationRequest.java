package com.turfmanagement.customer.dto;

import com.turfmanagement.customer.enums.Role;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@NoArgsConstructor
@Builder
@AllArgsConstructor
public class CustomerRegistrationRequest {
	
	@Schema(
			description = "Unique username",
			example = "name"
			)
	@NotBlank(message = "Username is required")
	@Size(min=3, max=50, message="Username must contain 3 - 50 characters")
	private String username;
	
	@Schema(
			description = "Customer password",
			example = "Password123",
			accessMode = Schema.AccessMode.WRITE_ONLY
			)
	@NotBlank(message = "Password is required")
	@Size(
			min = 8,
			max = 100,
			message = "Password must contain 8 - 100 characters"
	)
	@Pattern(
			regexp = "^(?=.*[a-z])(?=.*[A-Z])(?=.*\\d)(?=.*[@$!%*?&])[A-Za-z\\d@$!%*?&]{8,100}$",
			message = "Password must contain at least one uppercase letter, one lowercase letter, one number, and one special character"
	)
	private String password;
	
	
	@Schema(
			description = "Unique email address",
			example = "name@example.com"
			)
	@NotBlank(message = "Email is required")
	@Size(max = 100, message = "Email cannot exceed 100 characters")
	@Email(message = "Enter a valid email address")
	private String email;
	
	
	@Schema(
			description = "10-digit contact number",
			example = "9876543210"
			)
	@NotBlank(message = "Contact Number is required")
	@Pattern(
			regexp = "^[6-9][0-9]{9}$",
			message = "Contact number must be a valid 10-digit Indian mobile number"
			)
	private String contactNumber;	
	
	
	@Schema(description = "Registration role.",
			example = "CUSTOMER",
			allowableValues = {"CUSTOMER", "OWNER"})
	@NotNull(message = "Role is required")
	private Role role;
	
}
