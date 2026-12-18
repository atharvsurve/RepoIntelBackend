package com.turfmanagement.customer.service;

import java.util.List;

import com.turfmanagement.customer.dto.CustomerLoginRequest;
import com.turfmanagement.customer.dto.CustomerLoginResponse;
import com.turfmanagement.customer.dto.CustomerRegistrationRequest;
import com.turfmanagement.customer.dto.CustomerResponse;
import com.turfmanagement.customer.dto.CustomerUpdateRequest;
import com.turfmanagement.customer.dto.PasswordChangeRequest;

public interface CustomerService {

	CustomerResponse registerCustomer(CustomerRegistrationRequest request);
	CustomerResponse updateCustomerByAdmin(
			Long customerId,
			CustomerUpdateRequest request
	);

	void deleteCustomerByAdmin(
			Long customerId
	);
	CustomerResponse getCustomerById(Long id);

	List<CustomerResponse> getAllCustomers();

	CustomerLoginResponse loginCustomer(CustomerLoginRequest request);

	CustomerResponse updateMyProfile(String username, CustomerUpdateRequest request);

	void changePassword(String username, PasswordChangeRequest request);

	CustomerResponse getMyProfile(String username);
}
