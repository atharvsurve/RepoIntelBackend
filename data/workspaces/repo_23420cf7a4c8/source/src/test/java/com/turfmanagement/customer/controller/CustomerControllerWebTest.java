package com.turfmanagement.customer.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.turfmanagement.customer.dto.CustomerLoginRequest;
import com.turfmanagement.customer.dto.CustomerLoginResponse;
import com.turfmanagement.customer.dto.CustomerRegistrationRequest;
import com.turfmanagement.customer.dto.CustomerResponse;
import com.turfmanagement.customer.dto.CustomerUpdateRequest;
import com.turfmanagement.customer.dto.PasswordChangeRequest;
import com.turfmanagement.customer.enums.Role;
import com.turfmanagement.customer.service.CustomerService;

@WebMvcTest(CustomerController.class)
@AutoConfigureMockMvc(addFilters = false)
class CustomerControllerWebTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final String USERNAME = "testcustomer51";
    private static final String EMAIL = "testcustomer51@example.com";
    private static final String CONTACT_NUMBER = "9876543251";
    private static final String ACCESS_TOKEN = "test.jwt.token";

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private CustomerService customerService;

    @Nested
    @DisplayName("POST /api/customers/register")
    class RegistrationTests {

        @Test
        @DisplayName("should return 201 for a valid CUSTOMER registration")
        void shouldRegisterCustomer() throws Exception {
            when(customerService.registerCustomer(any(CustomerRegistrationRequest.class)))
                    .thenReturn(createCustomerResponse());

            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validRegistrationJson()))
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.id").value(5))
                    .andExpect(jsonPath("$.username").value(USERNAME))
                    .andExpect(jsonPath("$.email").value(EMAIL))
                    .andExpect(jsonPath("$.contactNumber").value(CONTACT_NUMBER))
                    .andExpect(jsonPath("$.role").value("CUSTOMER"));

            verify(customerService)
                    .registerCustomer(any(CustomerRegistrationRequest.class));
        }

        @Test
        @DisplayName("should return 400 when username is blank")
        void shouldRejectBlankUsername() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"",
                                      "password":"Customer@123",
                                      "email":"testcustomer51@example.com",
                                      "contactNumber":"9876543251",
                                      "role":"CUSTOMER"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }

        @Test
        @DisplayName("should return 400 when username is shorter than three characters")
        void shouldRejectShortUsername() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"ab",
                                      "password":"Customer@123",
                                      "email":"testcustomer51@example.com",
                                      "contactNumber":"9876543251",
                                      "role":"CUSTOMER"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }

        @Test
        @DisplayName("should return 400 for a weak password")
        void shouldRejectWeakPassword() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"testcustomer51",
                                      "password":"password",
                                      "email":"testcustomer51@example.com",
                                      "contactNumber":"9876543251",
                                      "role":"CUSTOMER"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }

        @Test
        @DisplayName("should return 400 for an invalid email")
        void shouldRejectInvalidEmail() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"testcustomer51",
                                      "password":"Customer@123",
                                      "email":"invalid-email",
                                      "contactNumber":"9876543251",
                                      "role":"CUSTOMER"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }

        @Test
        @DisplayName("should return 400 for an invalid Indian mobile number")
        void shouldRejectInvalidContactNumber() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"testcustomer51",
                                      "password":"Customer@123",
                                      "email":"testcustomer51@example.com",
                                      "contactNumber":"12345",
                                      "role":"CUSTOMER"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }

        @Test
        @DisplayName("should return 400 when role is missing")
        void shouldRejectMissingRole() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"testcustomer51",
                                      "password":"Customer@123",
                                      "email":"testcustomer51@example.com",
                                      "contactNumber":"9876543251"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }

        @Test
        @DisplayName("should return 400 for malformed registration JSON")
        void shouldRejectMalformedRegistrationJson() throws Exception {
            mockMvc.perform(post("/api/customers/register")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("{\"username\":}"))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).registerCustomer(any());
        }
    }

    @Nested
    @DisplayName("POST /api/customers/login")
    class LoginTests {

        @Test
        @DisplayName("should return 200 and Bearer token for valid login")
        void shouldLoginCustomer() throws Exception {
            when(customerService.loginCustomer(any(CustomerLoginRequest.class)))
                    .thenReturn(createLoginResponse());

            mockMvc.perform(post("/api/customers/login")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validLoginJson()))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.message").value("Login successful"))
                    .andExpect(jsonPath("$.id").value(5))
                    .andExpect(jsonPath("$.username").value(USERNAME))
                    .andExpect(jsonPath("$.role").value("CUSTOMER"))
                    .andExpect(jsonPath("$.accessToken").value(ACCESS_TOKEN))
                    .andExpect(jsonPath("$.tokenType").value("Bearer"))
                    .andExpect(jsonPath("$.expiresIn").value(3600));

            verify(customerService).loginCustomer(any(CustomerLoginRequest.class));
        }

        @Test
        @DisplayName("should return 400 when login username is blank")
        void shouldRejectBlankLoginUsername() throws Exception {
            mockMvc.perform(post("/api/customers/login")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"",
                                      "password":"Customer@123"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).loginCustomer(any());
        }

        @Test
        @DisplayName("should return 400 when login password is too short")
        void shouldRejectShortLoginPassword() throws Exception {
            mockMvc.perform(post("/api/customers/login")
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "username":"testcustomer51",
                                      "password":"short"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).loginCustomer(any());
        }
    }

    @Nested
    @DisplayName("GET Customer APIs")
    class GetCustomerTests {

        @Test
        @DisplayName("should return customer by ID")
        void shouldGetCustomerById() throws Exception {
            when(customerService.getCustomerById(CUSTOMER_ID))
                    .thenReturn(createCustomerResponse());

            mockMvc.perform(get("/api/customers/5"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.id").value(5))
                    .andExpect(jsonPath("$.username").value(USERNAME));

            verify(customerService).getCustomerById(CUSTOMER_ID);
        }

        @Test
        @DisplayName("should return 400 for a non-numeric customer ID")
        void shouldRejectNonNumericCustomerId() throws Exception {
            mockMvc.perform(get("/api/customers/not-a-number"))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).getCustomerById(any());
        }

        @Test
        @DisplayName("should return all customers")
        void shouldGetAllCustomers() throws Exception {
            when(customerService.getAllCustomers())
                    .thenReturn(List.of(createCustomerResponse()));

            mockMvc.perform(get("/api/customers"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$").isArray())
                    .andExpect(jsonPath("$.length()").value(1))
                    .andExpect(jsonPath("$[0].id").value(5));

            verify(customerService).getAllCustomers();
        }
    }

    @Nested
    @DisplayName("Authenticated Profile APIs")
    class ProfileTests {

        @Test
        @DisplayName("should return the authenticated customer's profile")
        void shouldGetMyProfile() throws Exception {
            when(customerService.getMyProfile(USERNAME))
                    .thenReturn(createCustomerResponse());

            mockMvc.perform(get("/api/customers/me")
                            .principal(authentication()))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.username").value(USERNAME))
                    .andExpect(jsonPath("$.email").value(EMAIL));

            verify(customerService).getMyProfile(USERNAME);
        }

        @Test
        @DisplayName("should update authenticated customer's profile")
        void shouldUpdateMyProfile() throws Exception {
            CustomerResponse updated = createCustomerResponse();
            updated.setEmail("updated@example.com");
            updated.setContactNumber("9123456789");

            when(customerService.updateMyProfile(
                    eq(USERNAME),
                    any(CustomerUpdateRequest.class)
            )).thenReturn(updated);

            mockMvc.perform(put("/api/customers/me")
                            .principal(authentication())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validUpdateJson()))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.email").value("updated@example.com"))
                    .andExpect(jsonPath("$.contactNumber").value("9123456789"));

            verify(customerService).updateMyProfile(
                    eq(USERNAME),
                    any(CustomerUpdateRequest.class)
            );
        }

        @Test
        @DisplayName("should return 400 for an invalid update email")
        void shouldRejectInvalidUpdateEmail() throws Exception {
            mockMvc.perform(put("/api/customers/me")
                            .principal(authentication())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "email":"invalid-email",
                                      "contactNumber":"9123456789"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).updateMyProfile(any(), any());
        }

        @Test
        @DisplayName("should return 400 for an invalid updated contact number")
        void shouldRejectInvalidUpdateContactNumber() throws Exception {
            mockMvc.perform(put("/api/customers/me")
                            .principal(authentication())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "email":"updated@example.com",
                                      "contactNumber":"12345"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).updateMyProfile(any(), any());
        }
    }

    @Nested
    @DisplayName("PUT /api/customers/me/password")
    class PasswordChangeTests {

        @Test
        @DisplayName("should change authenticated customer's password")
        void shouldChangePassword() throws Exception {
            mockMvc.perform(put("/api/customers/me/password")
                            .principal(authentication())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validPasswordChangeJson()))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.message")
                            .value("Password changed successfully"));

            verify(customerService).changePassword(
                    eq(USERNAME),
                    any(PasswordChangeRequest.class)
            );
        }

        @Test
        @DisplayName("should return 400 when current password is blank")
        void shouldRejectBlankCurrentPassword() throws Exception {
            mockMvc.perform(put("/api/customers/me/password")
                            .principal(authentication())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "currentPassword":"",
                                      "newPassword":"NewCustomer@456"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).changePassword(any(), any());
        }

        @Test
        @DisplayName("should return 400 when new password is shorter than eight characters")
        void shouldRejectShortNewPassword() throws Exception {
            mockMvc.perform(put("/api/customers/me/password")
                            .principal(authentication())
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "currentPassword":"Customer@123",
                                      "newPassword":"short"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(customerService, never()).changePassword(any(), any());
        }
    }

    private UsernamePasswordAuthenticationToken authentication() {
        return new UsernamePasswordAuthenticationToken(
                USERNAME,
                null,
                List.of()
        );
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

    private String validRegistrationJson() {
        return """
                {
                  "username":"testcustomer51",
                  "password":"Customer@123",
                  "email":"testcustomer51@example.com",
                  "contactNumber":"9876543251",
                  "role":"CUSTOMER"
                }
                """;
    }

    private String validLoginJson() {
        return """
                {
                  "username":"testcustomer51",
                  "password":"Customer@123"
                }
                """;
    }

    private String validUpdateJson() {
        return """
                {
                  "email":"updated@example.com",
                  "contactNumber":"9123456789"
                }
                """;
    }

    private String validPasswordChangeJson() {
        return """
                {
                  "currentPassword":"Customer@123",
                  "newPassword":"NewCustomer@456"
                }
                """;
    }
}
