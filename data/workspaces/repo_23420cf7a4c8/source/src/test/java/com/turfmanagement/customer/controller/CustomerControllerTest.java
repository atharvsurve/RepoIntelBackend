package com.turfmanagement.customer.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;

import com.turfmanagement.customer.dto.ApiMessageResponse;
import com.turfmanagement.customer.dto.CustomerLoginRequest;
import com.turfmanagement.customer.dto.CustomerLoginResponse;
import com.turfmanagement.customer.dto.CustomerRegistrationRequest;
import com.turfmanagement.customer.dto.CustomerResponse;
import com.turfmanagement.customer.dto.CustomerUpdateRequest;
import com.turfmanagement.customer.dto.PasswordChangeRequest;
import com.turfmanagement.customer.enums.Role;
import com.turfmanagement.customer.service.CustomerService;

@ExtendWith(MockitoExtension.class)
class CustomerControllerTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final String USERNAME = "testcustomer51";
    private static final String EMAIL = "testcustomer51@example.com";
    private static final String CONTACT_NUMBER = "9876543251";
    private static final String ACCESS_TOKEN = "test.jwt.token";

    @Mock
    private CustomerService customerService;

    @Mock
    private Authentication authentication;

    private CustomerController customerController;

    @BeforeEach
    void setUp() {
        customerController = new CustomerController(customerService);
    }

    @Nested
    @DisplayName("Register Customer")
    class RegisterCustomerTests {

        @Test
        @DisplayName("should return 201 when customer is registered")
        void shouldRegisterCustomer() {
            CustomerRegistrationRequest request = createRegistrationRequest();
            CustomerResponse expected = createCustomerResponse();

            when(customerService.registerCustomer(request)).thenReturn(expected);

            ResponseEntity<CustomerResponse> response =
                    customerController.registerCustomer(request);

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.CREATED);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getBody().getUsername()).isEqualTo(USERNAME);
            assertThat(response.getBody().getEmail()).isEqualTo(EMAIL);
            assertThat(response.getBody().getContactNumber())
                    .isEqualTo(CONTACT_NUMBER);
            assertThat(response.getBody().getRole()).isEqualTo(Role.CUSTOMER);

            verify(customerService).registerCustomer(request);
        }

        @Test
        @DisplayName("should pass the exact registration request to service")
        void shouldPassRegistrationRequestToService() {
            CustomerRegistrationRequest request = createRegistrationRequest();
            when(customerService.registerCustomer(request))
                    .thenReturn(createCustomerResponse());

            customerController.registerCustomer(request);

            verify(customerService).registerCustomer(request);
        }
    }

    @Nested
    @DisplayName("Login Customer")
    class LoginCustomerTests {

        @Test
        @DisplayName("should return 200 and login response")
        void shouldLoginCustomer() {
            CustomerLoginRequest request = createLoginRequest();
            CustomerLoginResponse expected = createLoginResponse();

            when(customerService.loginCustomer(request)).thenReturn(expected);

            ResponseEntity<CustomerLoginResponse> response =
                    customerController.loginCustomer(request);

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getMessage()).isEqualTo("Login successful");
            assertThat(response.getBody().getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getBody().getUsername()).isEqualTo(USERNAME);
            assertThat(response.getBody().getAccessToken()).isEqualTo(ACCESS_TOKEN);
            assertThat(response.getBody().getTokenType()).isEqualTo("Bearer");
            assertThat(response.getBody().getExpiresIn()).isEqualTo(3600);

            verify(customerService).loginCustomer(request);
        }

        @Test
        @DisplayName("should pass the exact login request to service")
        void shouldPassLoginRequestToService() {
            CustomerLoginRequest request = createLoginRequest();
            when(customerService.loginCustomer(request))
                    .thenReturn(createLoginResponse());

            customerController.loginCustomer(request);

            verify(customerService).loginCustomer(request);
        }
    }

    @Nested
    @DisplayName("Get Customer By ID")
    class GetCustomerByIdTests {

        @Test
        @DisplayName("should return 200 and customer by ID")
        void shouldGetCustomerById() {
            when(customerService.getCustomerById(CUSTOMER_ID))
                    .thenReturn(createCustomerResponse());

            ResponseEntity<CustomerResponse> response =
                    customerController.getCustomerById(CUSTOMER_ID);

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getBody().getUsername()).isEqualTo(USERNAME);

            verify(customerService).getCustomerById(CUSTOMER_ID);
        }
    }

    @Nested
    @DisplayName("Get All Customers")
    class GetAllCustomersTests {

        @Test
        @DisplayName("should return 200 and all customers")
        void shouldGetAllCustomers() {
            CustomerResponse customer = createCustomerResponse();
            CustomerResponse owner = createCustomerResponse();
            owner.setId(6L);
            owner.setUsername("owner51");
            owner.setEmail("owner51@example.com");
            owner.setRole(Role.OWNER);

            when(customerService.getAllCustomers())
                    .thenReturn(List.of(customer, owner));

            ResponseEntity<List<CustomerResponse>> response =
                    customerController.getAllCustomers();

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull().hasSize(2);
            assertThat(response.getBody())
                    .extracting(CustomerResponse::getRole)
                    .containsExactly(Role.CUSTOMER, Role.OWNER);

            verify(customerService).getAllCustomers();
        }

        @Test
        @DisplayName("should return 200 and empty list when no customers exist")
        void shouldReturnEmptyCustomerList() {
            when(customerService.getAllCustomers()).thenReturn(List.of());

            ResponseEntity<List<CustomerResponse>> response =
                    customerController.getAllCustomers();

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull().isEmpty();

            verify(customerService).getAllCustomers();
        }
    }

    @Nested
    @DisplayName("Get My Profile")
    class GetMyProfileTests {

        @Test
        @DisplayName("should obtain username from Authentication and return profile")
        void shouldGetMyProfile() {
            when(authentication.getName()).thenReturn(USERNAME);
            when(customerService.getMyProfile(USERNAME))
                    .thenReturn(createCustomerResponse());

            ResponseEntity<CustomerResponse> response =
                    customerController.getMyProfile(authentication);

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getUsername()).isEqualTo(USERNAME);
            assertThat(response.getBody().getEmail()).isEqualTo(EMAIL);

            verify(authentication).getName();
            verify(customerService).getMyProfile(USERNAME);
        }
    }

    @Nested
    @DisplayName("Update My Profile")
    class UpdateMyProfileTests {

        @Test
        @DisplayName("should obtain username from Authentication and update profile")
        void shouldUpdateMyProfile() {
            CustomerUpdateRequest request = createUpdateRequest();
            CustomerResponse updated = createCustomerResponse();
            updated.setEmail("updated@example.com");
            updated.setContactNumber("9123456789");

            when(authentication.getName()).thenReturn(USERNAME);
            when(customerService.updateMyProfile(USERNAME, request))
                    .thenReturn(updated);

            ResponseEntity<CustomerResponse> response =
                    customerController.updateMyProfile(authentication, request);

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getEmail())
                    .isEqualTo("updated@example.com");
            assertThat(response.getBody().getContactNumber())
                    .isEqualTo("9123456789");
            assertThat(response.getBody().getRole()).isEqualTo(Role.CUSTOMER);

            verify(authentication).getName();
            verify(customerService).updateMyProfile(USERNAME, request);
        }
    }

    @Nested
    @DisplayName("Change Password")
    class ChangePasswordTests {

        @Test
        @DisplayName("should return 200 when password is changed")
        void shouldChangePassword() {
            PasswordChangeRequest request = createPasswordChangeRequest();
            when(authentication.getName()).thenReturn(USERNAME);

            ResponseEntity<ApiMessageResponse> response =
                    customerController.changePassword(authentication, request);

            assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
            assertThat(response.getBody()).isNotNull();
            assertThat(response.getBody().getMessage())
                    .isEqualTo("Password changed successfully");

            verify(authentication).getName();
            verify(customerService).changePassword(USERNAME, request);
        }
    }

    private CustomerRegistrationRequest createRegistrationRequest() {
        CustomerRegistrationRequest request = new CustomerRegistrationRequest();
        request.setUsername(USERNAME);
        request.setPassword("Customer@123");
        request.setEmail(EMAIL);
        request.setContactNumber(CONTACT_NUMBER);
        request.setRole(Role.CUSTOMER);
        return request;
    }

    private CustomerLoginRequest createLoginRequest() {
        CustomerLoginRequest request = new CustomerLoginRequest();
        request.setUsername(USERNAME);
        request.setPassword("Customer@123");
        return request;
    }

    private CustomerUpdateRequest createUpdateRequest() {
        CustomerUpdateRequest request = new CustomerUpdateRequest();
        request.setEmail("updated@example.com");
        request.setContactNumber("9123456789");
        return request;
    }

    private PasswordChangeRequest createPasswordChangeRequest() {
        PasswordChangeRequest request = new PasswordChangeRequest();
        request.setCurrentPassword("Customer@123");
        request.setNewPassword("NewCustomer@456");
        return request;
    }

    private CustomerResponse createCustomerResponse() {
        return CustomerResponse.builder()
                .id(CUSTOMER_ID)
                .username(USERNAME)
                .email(EMAIL)
                .contactNumber(CONTACT_NUMBER)
                .role(Role.CUSTOMER)
                .build();
    }

    private CustomerLoginResponse createLoginResponse() {
        return CustomerLoginResponse.builder()
                .message("Login successful")
                .id(CUSTOMER_ID)
                .username(USERNAME)
                .email(EMAIL)
                .contactNumber(CONTACT_NUMBER)
                .role(Role.CUSTOMER)
                .accessToken(ACCESS_TOKEN)
                .tokenType("Bearer")
                .expiresIn(3600)
                .build();
    }
}
