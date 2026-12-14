package com.example.service;

import com.example.dto.CustomerRegistrationRequest;
import com.example.dto.CustomerResponse;
import com.example.repository.CustomerRepository;

public class CustomerServiceImplTest {
    private CustomerRepository customerRepository;
    private CustomerServiceImpl customerService;

    @Test
    void shouldTrimAndRegisterCustomer() {
        CustomerRegistrationRequest request = createRegistrationRequest();
        when(customerRepository.existsByUsernameIgnoreCase("alice")).thenReturn(false);
        when(customerRepository.existsByEmailIgnoreCase("a@example.com")).thenReturn(false);

        CustomerResponse resp = customerService.registerCustomer(request);

        verify(customerRepository).save("alice", "hash", "a@example.com");
    }

    @Test
    void shouldLookupCustomerById() {
        when(customerRepository.findById(1L)).thenReturn(createCustomerResponse());

        customerService.getCustomerById(1L);

        verify(customerRepository).findById(1L);
    }

    private CustomerRegistrationRequest createRegistrationRequest() {
        return new CustomerRegistrationRequest();
    }

    private CustomerResponse createCustomerResponse() {
        return new CustomerResponse();
    }
}
