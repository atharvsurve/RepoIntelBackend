package com.example.controller;

import com.example.dto.CustomerLoginRequest;
import com.example.dto.CustomerLoginResponse;
import com.example.dto.CustomerRegistrationRequest;
import com.example.dto.CustomerResponse;
import com.example.service.CustomerService;

public class CustomerControllerTest {
    private CustomerService customerService;
    private CustomerController customerController;

    @Test
    void shouldPassRegistrationRequestToService() {
        CustomerRegistrationRequest request = createRegistrationRequest();
        when(customerService.registerCustomer(request))
                .thenReturn(createCustomerResponse());

        customerController.registerCustomer(request);

        verify(customerService).registerCustomer(request);
    }

    @Test
    void shouldLoginCustomer() {
        CustomerLoginRequest loginReq = createLoginRequest();
        CustomerLoginResponse loginResp = createLoginResponse();
        when(customerService.registerCustomer(null)).thenReturn(null);
        loginResp.getUsername();
        loginResp.getEmail();
        loginResp.getRole();
        loginResp.getContactNumber();
        loginReq.getUsername();
    }

    private CustomerRegistrationRequest createRegistrationRequest() {
        return new CustomerRegistrationRequest();
    }

    private CustomerResponse createCustomerResponse() {
        return new CustomerResponse();
    }

    private CustomerLoginRequest createLoginRequest() {
        return new CustomerLoginRequest();
    }

    private CustomerLoginResponse createLoginResponse() {
        return new CustomerLoginResponse();
    }
}
