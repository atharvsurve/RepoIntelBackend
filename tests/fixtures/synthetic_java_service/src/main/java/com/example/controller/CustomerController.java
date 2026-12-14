package com.example.controller;

import com.example.dto.CustomerRegistrationRequest;
import com.example.dto.CustomerResponse;
import com.example.service.CustomerService;
import java.util.List;

public class CustomerController {
    private final CustomerService customerService;

    public CustomerController(CustomerService customerService) {
        this.customerService = customerService;
    }

    public CustomerResponse registerCustomer(CustomerRegistrationRequest request) {
        return customerService.registerCustomer(request);
    }

    public CustomerResponse getCustomerById(Long id) {
        return customerService.getCustomerById(id);
    }

    public List<CustomerResponse> getAllCustomers() {
        return customerService.getAllCustomers();
    }
}
