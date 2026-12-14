package com.example.service;

import com.example.dto.CustomerRegistrationRequest;
import com.example.dto.CustomerResponse;
import java.util.List;

public interface CustomerService {
    CustomerResponse registerCustomer(CustomerRegistrationRequest request);

    CustomerResponse getCustomerById(Long id);

    List<CustomerResponse> getAllCustomers();
}
