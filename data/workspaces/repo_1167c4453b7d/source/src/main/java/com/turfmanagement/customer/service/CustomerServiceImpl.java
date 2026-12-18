package com.turfmanagement.customer.service;

import java.util.List;

import jakarta.transaction.Transactional;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import com.turfmanagement.customer.dto.CustomerLoginRequest;
import com.turfmanagement.customer.dto.CustomerLoginResponse;
import com.turfmanagement.customer.dto.CustomerRegistrationRequest;
import com.turfmanagement.customer.dto.CustomerResponse;
import com.turfmanagement.customer.dto.CustomerUpdateRequest;
import com.turfmanagement.customer.dto.PasswordChangeRequest;
import com.turfmanagement.customer.entity.Customer;
import com.turfmanagement.customer.enums.Role;
import com.turfmanagement.customer.exception.CustomerNotFoundException;
import com.turfmanagement.customer.exception.DuplicateCustomerException;
import com.turfmanagement.customer.exception.InvalidCredentialsException;
import com.turfmanagement.customer.exception.InvalidPasswordException;
import com.turfmanagement.customer.exception.InvalidRoleException;
import com.turfmanagement.customer.repository.CustomerRepository;

import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class CustomerServiceImpl implements CustomerService {

	private final CustomerRepository customerRepository;
	private final PasswordEncoder passwordEncoder;
	private final JwtService jwtService;
	String expString = "Customer not found with name: ";
	@Override
	public CustomerResponse registerCustomer(CustomerRegistrationRequest request) {
		validateRegistrationRequest(request);

		Customer customer = Customer.builder().username(request.getUsername().trim())
				.password(passwordEncoder.encode(request.getPassword())).email(request.getEmail())
				.contactNumber(request.getContactNumber().trim()).role(request.getRole()).build();

		Customer savedCustomer = customerRepository.save(customer);

		return mapToCustomerResponse(savedCustomer);
	}

	@Override
	public CustomerResponse getCustomerById(Long id) {
		Customer customer = customerRepository.findById(id)
				.orElseThrow(() -> new CustomerNotFoundException("Customer not found with id: " + id));

		return mapToCustomerResponse(customer);

	}

	@Override
	public List<CustomerResponse> getAllCustomers() {
		return customerRepository.findAll().stream().map(this::mapToCustomerResponse).toList();
	}

	private CustomerResponse mapToCustomerResponse(Customer customer) {
		return CustomerResponse.builder().id(customer.getId()).username(customer.getUsername())
				.email(customer.getEmail()).contactNumber(customer.getContactNumber()).role(customer.getRole()).build();
	}

	private void validateRegistrationRequest(CustomerRegistrationRequest request) {

		String username = request.getUsername().trim();
		String email = request.getEmail().trim().toLowerCase();
		String contactNumber = request.getContactNumber().trim();

		if (request.getRole() == Role.ADMIN) {
			throw new InvalidRoleException("ADMIN registration is not allowed through the public API");

		}

		if (customerRepository.existsByUsernameIgnoreCase(username)) {
			throw new DuplicateCustomerException("Username already exists : " + username);
		}

		if (customerRepository.existsByEmailIgnoreCase(email)) {
			throw new DuplicateCustomerException("Email is already registered: " + email);
		}

		if (customerRepository.existsByContactNumber(contactNumber)) {
			throw new DuplicateCustomerException("Contact number is already registered : " + contactNumber);
		}
	}
	@Override
	@Transactional
	public CustomerResponse updateCustomerByAdmin(
			Long customerId,
			CustomerUpdateRequest request
	) {

		if (customerId == null) {
			throw new IllegalArgumentException(
					"Customer ID is required"
			);
		}

		Customer customer =
				customerRepository
						.findById(customerId)
						.orElseThrow(() ->
								new CustomerNotFoundException(
										"Customer not found with id: "
												+ customerId
								)
						);

		String newEmail =
				request.getEmail()
						.trim()
						.toLowerCase();

		String newContactNumber =
				request.getContactNumber()
						.trim();

		customerRepository
				.findByEmailIgnoreCase(newEmail)
				.filter(existingCustomer ->
						!existingCustomer.getId()
								.equals(customerId)
				)
				.ifPresent(existingCustomer -> {
					throw new DuplicateCustomerException(
							"Email is already registered: "
									+ newEmail
					);
				});

		customerRepository
				.findByContactNumber(
						newContactNumber
				)
				.filter(existingCustomer ->
						!existingCustomer.getId()
								.equals(customerId)
				)
				.ifPresent(existingCustomer -> {
					throw new DuplicateCustomerException(
							"Contact number is already registered: "
									+ newContactNumber
					);
				});

		customer.setEmail(newEmail);

		customer.setContactNumber(
				newContactNumber
		);

		Customer updatedCustomer =
				customerRepository.save(
						customer
				);

		return mapToCustomerResponse(
				updatedCustomer
		);
	}

	@Override
	@Transactional
	public void deleteCustomerByAdmin(
			Long customerId
	) {

		if (customerId == null) {
			throw new IllegalArgumentException(
					"Customer ID is required"
			);
		}

		Customer customer =
				customerRepository
						.findById(customerId)
						.orElseThrow(() ->
								new CustomerNotFoundException(
										"Customer not found with id: "
												+ customerId
								)
						);

		customerRepository.delete(customer);
	}
	@Override
	public CustomerLoginResponse loginCustomer(CustomerLoginRequest request) {

		String username = request.getUsername().trim();
		Customer customer = customerRepository.findByUsernameIgnoreCase(username)
				.orElseThrow(() -> new InvalidCredentialsException("Invalid username or password"));

		boolean passwordMatches = passwordEncoder.matches(request.getPassword(), customer.getPassword());

		if (!passwordMatches) {
			throw new InvalidCredentialsException("Invalid username or password");
		} else {

			String accessToken = jwtService.generateToken(customer);

			return CustomerLoginResponse.builder().message("Login successful").id(customer.getId())
					.username(customer.getUsername()).email(customer.getEmail())
					.contactNumber(customer.getContactNumber()).role(customer.getRole()).accessToken(accessToken)
					.tokenType("Bearer").expiresIn(36000).build();

		}
	}

	@Override
	public void changePassword(
	        String username,
	        PasswordChangeRequest request) {
		Customer customer = customerRepository.findByUsernameIgnoreCase(username)
				.orElseThrow(() -> new CustomerNotFoundException(expString + username));

	    boolean currentPasswordMatches =
	            passwordEncoder.matches(
	                    request.getCurrentPassword(),
	                    customer.getPassword()
	            );

	    if (!currentPasswordMatches) {
	        throw new InvalidPasswordException(
	                "Current password is incorrect"
	        );
	    }

	    boolean sameAsCurrentPassword =
	            passwordEncoder.matches(
	                    request.getNewPassword(),
	                    customer.getPassword()
	            );

	    if (sameAsCurrentPassword) {
	        throw new InvalidPasswordException(
	                "New password must be different from the current password"
	        );
	    }

	    String encodedNewPassword =
	            passwordEncoder.encode(
	                    request.getNewPassword()
	            );

	    customer.setPassword(encodedNewPassword);

	    customerRepository.save(customer);
	}

	@Override
	public CustomerResponse getMyProfile(String username) {

		Customer customer = customerRepository.findByUsernameIgnoreCase(username)
				.orElseThrow(() -> new CustomerNotFoundException("Customer not found with name: " + username));

		return mapToCustomerResponse(customer);
	}

	@Override
	public CustomerResponse updateMyProfile(String username, CustomerUpdateRequest request) {

		Customer customer = customerRepository.findByUsernameIgnoreCase(username).orElseThrow(() -> new CustomerNotFoundException("Customer not found with name: " + username));

		String newEmail = request.getEmail().trim().toLowerCase();

		String newContactNumber = request.getContactNumber().trim();

		customerRepository.findByEmailIgnoreCase(newEmail)
				.filter(existingCustomer -> !existingCustomer.getId().equals(customer.getId()))
				.ifPresent(existingCustomer -> {
					throw new DuplicateCustomerException("Email is already registered: " + newEmail);
				});

		customerRepository.findByContactNumber(newContactNumber)
				.filter(existingCustomer -> !existingCustomer.getId().equals(customer.getId()))
				.ifPresent(existingCustomer -> {
					throw new DuplicateCustomerException("Contact number is already registered: " + newContactNumber);
				});

		customer.setEmail(newEmail);
		customer.setContactNumber(newContactNumber);

		Customer updatedCustomer = customerRepository.save(customer);

		return mapToCustomerResponse(updatedCustomer);
	}

}
