package com.turfmanagement.customer.controller;

import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.turfmanagement.customer.dto.ApiMessageResponse;
import com.turfmanagement.customer.dto.CustomerLoginRequest;
import com.turfmanagement.customer.dto.CustomerLoginResponse;
import com.turfmanagement.customer.dto.CustomerRegistrationRequest;
import com.turfmanagement.customer.dto.CustomerResponse;
import com.turfmanagement.customer.dto.CustomerUpdateRequest;
import com.turfmanagement.customer.dto.PasswordChangeRequest;
import com.turfmanagement.customer.service.CustomerService;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;

@RestController
@RequestMapping("/api/customers")
@RequiredArgsConstructor
@Tag(name = "Customer Management", description = "APIs for customer registration and retrieval")
public class CustomerController {

	private final CustomerService customerService;

	@Operation(summary = "Register a customer", description = "Registers a new CUSTOMER or OWNER")
	@PostMapping("/register")
	public ResponseEntity<CustomerResponse> registerCustomer(@Valid @RequestBody CustomerRegistrationRequest request) {
		CustomerResponse response = customerService.registerCustomer(request);
		return ResponseEntity.status(HttpStatus.CREATED).body(response);
	}

	@Operation(summary = "Get Customer by ID", description = "Returns a customer matching the supplied ID")
	@SecurityRequirement(name = "Bearer Authentication")
	@GetMapping("/{id}")
	public ResponseEntity<CustomerResponse> getCustomerById(@PathVariable("id") Long id) {
		CustomerResponse response = customerService.getCustomerById(id);
		return ResponseEntity.status(HttpStatus.OK).body(response);
	}

	@Operation(summary = "Get all customers", description = "Returns all registered customers")
	@SecurityRequirement(name = "Bearer Authentication")
	@GetMapping
	public ResponseEntity<List<CustomerResponse>> getAllCustomers() {
		List<CustomerResponse> customers = customerService.getAllCustomers();
		return ResponseEntity.status(HttpStatus.OK).body(customers);
	}

	@Operation(summary = "Customer login", description = "Verifies the customer's username and password")
	@PostMapping("/login")
	public ResponseEntity<CustomerLoginResponse> loginCustomer(@Valid @RequestBody CustomerLoginRequest request) {
		CustomerLoginResponse response = customerService.loginCustomer(request);

		return ResponseEntity.status(HttpStatus.OK).body(response);
	}

	@Operation(
			summary = "Update a customer as administrator",
			description = "Allows an administrator to update a customer's email and contact number"
	)
	@SecurityRequirement(
			name = "Bearer Authentication"
	)
	@PutMapping("/{id}")
	public ResponseEntity<CustomerResponse>
	updateCustomerByAdmin(
			@PathVariable("id")
			Long customerId,

			@Valid
			@RequestBody
			CustomerUpdateRequest request
	) {

		CustomerResponse response =
				customerService.updateCustomerByAdmin(
						customerId,
						request
				);

		return ResponseEntity.ok(response);
	}

	@Operation(
			summary = "Delete a customer as administrator",
			description = "Allows an administrator to permanently delete a customer"
	)
	@SecurityRequirement(
			name = "Bearer Authentication"
	)
	@DeleteMapping("/{id}")
	public ResponseEntity<ApiMessageResponse>
	deleteCustomerByAdmin(
			@PathVariable("id")
			Long customerId
	) {

		customerService.deleteCustomerByAdmin(
				customerId
		);

		ApiMessageResponse response =
				ApiMessageResponse.builder()
						.message(
								"Customer deleted successfully"
						)
						.build();

		return ResponseEntity.ok(response);
	}
	@Operation(summary = "View own profile", description = "Returns the profile of the authenticated customer")
	@SecurityRequirement(name = "Bearer Authentication")
	@GetMapping("/me")
	public ResponseEntity<CustomerResponse> getMyProfile(Authentication authentication) {
		String username = authentication.getName();
		CustomerResponse response = customerService.getMyProfile(username);
		return ResponseEntity.ok(response);
	}

	@Operation(summary = "Update own profile", description = "Updates email and contact number of the authenticated customer")
	@SecurityRequirement(name = "Bearer Authentication")
	@PutMapping("/me")
	public ResponseEntity<CustomerResponse> updateMyProfile(Authentication authentication,
			@Valid @RequestBody CustomerUpdateRequest request) {
		String username = authentication.getName();
		CustomerResponse response = customerService.updateMyProfile(username, request);
		return ResponseEntity.ok(response);
	}

	@Operation(summary = "Change password", description = "Changes the authenticated customer's password")
	@SecurityRequirement(name = "Bearer Authentication")
	@PutMapping("/me/password")
	public ResponseEntity<ApiMessageResponse> changePassword(
			Authentication authentication,
			@Valid @RequestBody PasswordChangeRequest request) {

		String username =
				authentication.getName();

		customerService.changePassword(
				username,
				request
		);

		ApiMessageResponse response =
				ApiMessageResponse.builder()
						.message(
								"Password changed successfully"
						)
						.build();

		return ResponseEntity.ok(response);
	}

}
