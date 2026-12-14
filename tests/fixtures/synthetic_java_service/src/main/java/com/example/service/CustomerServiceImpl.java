package com.example.service;

import com.example.dto.CustomerRegistrationRequest;
import com.example.dto.CustomerResponse;
import com.example.repository.CustomerRepository;
import java.util.List;

public class CustomerServiceImpl implements CustomerService {
    private final CustomerRepository customerRepository;
    private final PasswordEncoder passwordEncoder;

    public CustomerServiceImpl(CustomerRepository customerRepository, PasswordEncoder passwordEncoder) {
        this.customerRepository = customerRepository;
        this.passwordEncoder = passwordEncoder;
    }

    @Override
    public CustomerResponse registerCustomer(CustomerRegistrationRequest request) {
        validateRegistrationRequest(request);
        String hashed = passwordEncoder.encode(request.getPassword());
        return customerRepository.save(request.getUsername(), hashed, request.getEmail());
    }

    private void validateRegistrationRequest(CustomerRegistrationRequest request) {
        if ("ADMIN".equals(request.getRole())) {
            throw new IllegalArgumentException("ADMIN registration is not allowed");
        }
        if (customerRepository.existsByUsernameIgnoreCase(request.getUsername())) {
            throw new IllegalStateException("Duplicate username");
        }
        if (customerRepository.existsByEmailIgnoreCase(request.getEmail())) {
            throw new IllegalStateException("Duplicate email");
        }
    }

    @Override
    public CustomerResponse getCustomerById(Long id) {
        return customerRepository.findById(id);
    }

    @Override
    public List<CustomerResponse> getAllCustomers() {
        return customerRepository.findAll();
    }
}
