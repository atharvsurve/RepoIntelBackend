package com.turfmanagement.customer.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.crypto.password.PasswordEncoder;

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

@ExtendWith(MockitoExtension.class)
class CustomerServiceImplTest {

    private static final Long CUSTOMER_ID = 5L;
    private static final String USERNAME = "testcustomer51";
    private static final String RAW_PASSWORD = "Customer@123";
    private static final String ENCODED_PASSWORD = "$2a$10$encodedPassword";
    private static final String EMAIL = "testcustomer51@example.com";
    private static final String CONTACT_NUMBER = "9876543251";
    private static final String ACCESS_TOKEN = "test.jwt.token";

    @Mock
    private CustomerRepository customerRepository;

    @Mock
    private PasswordEncoder passwordEncoder;

    @Mock
    private JwtService jwtService;

    private CustomerServiceImpl customerService;

    @BeforeEach
    void setUp() {
        customerService = new CustomerServiceImpl(
                customerRepository,
                passwordEncoder,
                jwtService
        );
    }

    @Nested
    @DisplayName("Register Customer")
    class RegisterCustomerTests {

        @Test
        @DisplayName("should register a valid CUSTOMER with an encoded password")
        void shouldRegisterCustomer() {
            CustomerRegistrationRequest request = createRegistrationRequest(Role.CUSTOMER);

            when(customerRepository.existsByUsernameIgnoreCase(USERNAME)).thenReturn(false);
            when(customerRepository.existsByEmailIgnoreCase(EMAIL)).thenReturn(false);
            when(customerRepository.existsByContactNumber(CONTACT_NUMBER)).thenReturn(false);
            when(passwordEncoder.encode(RAW_PASSWORD)).thenReturn(ENCODED_PASSWORD);
            when(customerRepository.save(any(Customer.class)))
                    .thenAnswer(invocation -> {
                        Customer customer = invocation.getArgument(0);
                        customer.setId(CUSTOMER_ID);
                        return customer;
                    });

            CustomerResponse response = customerService.registerCustomer(request);

            assertThat(response.getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getUsername()).isEqualTo(USERNAME);
            assertThat(response.getEmail()).isEqualTo(EMAIL);
            assertThat(response.getContactNumber()).isEqualTo(CONTACT_NUMBER);
            assertThat(response.getRole()).isEqualTo(Role.CUSTOMER);

            ArgumentCaptor<Customer> customerCaptor =
                    ArgumentCaptor.forClass(Customer.class);

            verify(customerRepository).save(customerCaptor.capture());

            Customer savedCustomer = customerCaptor.getValue();
            assertThat(savedCustomer.getUsername()).isEqualTo(USERNAME);
            assertThat(savedCustomer.getPassword()).isEqualTo(ENCODED_PASSWORD);
            assertThat(savedCustomer.getPassword()).isNotEqualTo(RAW_PASSWORD);
            assertThat(savedCustomer.getRole()).isEqualTo(Role.CUSTOMER);

            verify(passwordEncoder).encode(RAW_PASSWORD);
        }

        @Test
        @DisplayName("should trim username and contact number during registration")
        void shouldTrimRegistrationFields() {
            CustomerRegistrationRequest request = createRegistrationRequest(Role.OWNER);
            request.setUsername("  " + USERNAME + "  ");
            request.setContactNumber("  " + CONTACT_NUMBER + "  ");

            when(customerRepository.existsByUsernameIgnoreCase(USERNAME)).thenReturn(false);
            when(customerRepository.existsByEmailIgnoreCase(EMAIL)).thenReturn(false);
            when(customerRepository.existsByContactNumber(CONTACT_NUMBER)).thenReturn(false);
            when(passwordEncoder.encode(RAW_PASSWORD)).thenReturn(ENCODED_PASSWORD);
            when(customerRepository.save(any(Customer.class)))
                    .thenAnswer(invocation -> {
                        Customer customer = invocation.getArgument(0);
                        customer.setId(CUSTOMER_ID);
                        return customer;
                    });

            CustomerResponse response = customerService.registerCustomer(request);

            assertThat(response.getUsername()).isEqualTo(USERNAME);
            assertThat(response.getContactNumber()).isEqualTo(CONTACT_NUMBER);
            assertThat(response.getRole()).isEqualTo(Role.OWNER);
        }

        @Test
        @DisplayName("should reject public ADMIN registration")
        void shouldRejectAdminRegistration() {
            CustomerRegistrationRequest request = createRegistrationRequest(Role.ADMIN);

            assertThatThrownBy(() -> customerService.registerCustomer(request))
                    .isInstanceOf(InvalidRoleException.class)
                    .hasMessage("ADMIN registration is not allowed through the public API");

            verify(customerRepository, never()).save(any(Customer.class));
            verifyNoInteractions(passwordEncoder, jwtService);
        }

        @Test
        @DisplayName("should reject a duplicate username ignoring case")
        void shouldRejectDuplicateUsername() {
            CustomerRegistrationRequest request = createRegistrationRequest(Role.CUSTOMER);
            when(customerRepository.existsByUsernameIgnoreCase(USERNAME)).thenReturn(true);

            assertThatThrownBy(() -> customerService.registerCustomer(request))
                    .isInstanceOf(DuplicateCustomerException.class)
                    .hasMessage("Username already exists : " + USERNAME);

            verify(customerRepository, never()).save(any(Customer.class));
            verify(passwordEncoder, never()).encode(any());
        }

        @Test
        @DisplayName("should reject a duplicate email ignoring case")
        void shouldRejectDuplicateEmail() {
            CustomerRegistrationRequest request = createRegistrationRequest(Role.CUSTOMER);
            request.setEmail("TESTCUSTOMER51@EXAMPLE.COM");

            when(customerRepository.existsByUsernameIgnoreCase(USERNAME)).thenReturn(false);
            when(customerRepository.existsByEmailIgnoreCase(EMAIL)).thenReturn(true);

            assertThatThrownBy(() -> customerService.registerCustomer(request))
                    .isInstanceOf(DuplicateCustomerException.class)
                    .hasMessage("Email is already registered: " + EMAIL);

            verify(customerRepository, never()).save(any(Customer.class));
            verify(passwordEncoder, never()).encode(any());
        }

        @Test
        @DisplayName("should reject a duplicate contact number")
        void shouldRejectDuplicateContactNumber() {
            CustomerRegistrationRequest request = createRegistrationRequest(Role.CUSTOMER);

            when(customerRepository.existsByUsernameIgnoreCase(USERNAME)).thenReturn(false);
            when(customerRepository.existsByEmailIgnoreCase(EMAIL)).thenReturn(false);
            when(customerRepository.existsByContactNumber(CONTACT_NUMBER)).thenReturn(true);

            assertThatThrownBy(() -> customerService.registerCustomer(request))
                    .isInstanceOf(DuplicateCustomerException.class)
                    .hasMessage("Contact number is already registered : " + CONTACT_NUMBER);

            verify(customerRepository, never()).save(any(Customer.class));
            verify(passwordEncoder, never()).encode(any());
        }
    }

    @Nested
    @DisplayName("Login Customer")
    class LoginCustomerTests {

        @Test
        @DisplayName("should return a Bearer JWT for valid credentials")
        void shouldLoginCustomer() {
            CustomerLoginRequest request = createLoginRequest();
            Customer customer = createCustomer(Role.CUSTOMER);

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(passwordEncoder.matches(RAW_PASSWORD, ENCODED_PASSWORD))
                    .thenReturn(true);
            when(jwtService.generateToken(customer)).thenReturn(ACCESS_TOKEN);

            CustomerLoginResponse response = customerService.loginCustomer(request);

            assertThat(response.getMessage()).isEqualTo("Login successful");
            assertThat(response.getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getUsername()).isEqualTo(USERNAME);
            assertThat(response.getEmail()).isEqualTo(EMAIL);
            assertThat(response.getContactNumber()).isEqualTo(CONTACT_NUMBER);
            assertThat(response.getRole()).isEqualTo(Role.CUSTOMER);
            assertThat(response.getAccessToken()).isEqualTo(ACCESS_TOKEN);
            assertThat(response.getTokenType()).isEqualTo("Bearer");
            assertThat(response.getExpiresIn()).isEqualTo(3600);

            verify(passwordEncoder).matches(RAW_PASSWORD, ENCODED_PASSWORD);
            verify(jwtService).generateToken(customer);
        }

        @Test
        @DisplayName("should reject an unknown username")
        void shouldRejectUnknownUsername() {
            CustomerLoginRequest request = createLoginRequest();
            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.empty());

            assertThatThrownBy(() -> customerService.loginCustomer(request))
                    .isInstanceOf(InvalidCredentialsException.class)
                    .hasMessage("Invalid username or password");

            verifyNoInteractions(passwordEncoder, jwtService);
        }

        @Test
        @DisplayName("should reject an incorrect password without creating a token")
        void shouldRejectIncorrectPassword() {
            CustomerLoginRequest request = createLoginRequest();
            Customer customer = createCustomer(Role.CUSTOMER);

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(passwordEncoder.matches(RAW_PASSWORD, ENCODED_PASSWORD))
                    .thenReturn(false);

            assertThatThrownBy(() -> customerService.loginCustomer(request))
                    .isInstanceOf(InvalidCredentialsException.class)
                    .hasMessage("Invalid username or password");

            verify(jwtService, never()).generateToken(any(Customer.class));
        }
    }

    @Nested
    @DisplayName("Get Customers")
    class GetCustomerTests {

        @Test
        @DisplayName("should return customer by ID")
        void shouldGetCustomerById() {
            Customer customer = createCustomer(Role.CUSTOMER);
            when(customerRepository.findById(CUSTOMER_ID))
                    .thenReturn(Optional.of(customer));

            CustomerResponse response = customerService.getCustomerById(CUSTOMER_ID);

            assertThat(response.getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getUsername()).isEqualTo(USERNAME);
            assertThat(response.getRole()).isEqualTo(Role.CUSTOMER);
        }

        @Test
        @DisplayName("should throw when customer ID does not exist")
        void shouldThrowWhenCustomerIdDoesNotExist() {
            when(customerRepository.findById(999L)).thenReturn(Optional.empty());

            assertThatThrownBy(() -> customerService.getCustomerById(999L))
                    .isInstanceOf(CustomerNotFoundException.class)
                    .hasMessage("Customer not found with id: 999");
        }

        @Test
        @DisplayName("should return all customers without exposing passwords")
        void shouldGetAllCustomers() {
            Customer first = createCustomer(Role.CUSTOMER);
            Customer second = createCustomer(Role.OWNER);
            second.setId(6L);
            second.setUsername("owner51");
            second.setEmail("owner51@example.com");

            when(customerRepository.findAll()).thenReturn(List.of(first, second));

            List<CustomerResponse> responses = customerService.getAllCustomers();

            assertThat(responses).hasSize(2);
            assertThat(responses)
                    .extracting(CustomerResponse::getRole)
                    .containsExactly(Role.CUSTOMER, Role.OWNER);
        }

        @Test
        @DisplayName("should return the authenticated customer's profile")
        void shouldGetMyProfile() {
            Customer customer = createCustomer(Role.CUSTOMER);
            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));

            CustomerResponse response = customerService.getMyProfile(USERNAME);

            assertThat(response.getId()).isEqualTo(CUSTOMER_ID);
            assertThat(response.getEmail()).isEqualTo(EMAIL);
            assertThat(response.getContactNumber()).isEqualTo(CONTACT_NUMBER);
        }

        @Test
        @DisplayName("should throw when profile username does not exist")
        void shouldThrowWhenProfileDoesNotExist() {
            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.empty());

            assertThatThrownBy(() -> customerService.getMyProfile(USERNAME))
                    .isInstanceOf(CustomerNotFoundException.class)
                    .hasMessage("Customer not found with name: " + USERNAME);
        }
    }

    @Nested
    @DisplayName("Change Password")
    class ChangePasswordTests {

        @Test
        @DisplayName("should encode and save a different new password")
        void shouldChangePassword() {
            Customer customer = createCustomer(Role.CUSTOMER);
            PasswordChangeRequest request = createPasswordChangeRequest();
            String encodedNewPassword = "$2a$10$newEncodedPassword";

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(passwordEncoder.matches(request.getCurrentPassword(), ENCODED_PASSWORD))
                    .thenReturn(true);
            when(passwordEncoder.matches(request.getNewPassword(), ENCODED_PASSWORD))
                    .thenReturn(false);
            when(passwordEncoder.encode(request.getNewPassword()))
                    .thenReturn(encodedNewPassword);

            customerService.changePassword(USERNAME, request);

            assertThat(customer.getPassword()).isEqualTo(encodedNewPassword);
            verify(passwordEncoder).encode(request.getNewPassword());
            verify(customerRepository).save(customer);
        }

        @Test
        @DisplayName("should reject an incorrect current password")
        void shouldRejectIncorrectCurrentPassword() {
            Customer customer = createCustomer(Role.CUSTOMER);
            PasswordChangeRequest request = createPasswordChangeRequest();

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(passwordEncoder.matches(request.getCurrentPassword(), ENCODED_PASSWORD))
                    .thenReturn(false);

            assertThatThrownBy(() -> customerService.changePassword(USERNAME, request))
                    .isInstanceOf(InvalidPasswordException.class)
                    .hasMessage("Current password is incorrect");

            verify(passwordEncoder, never()).encode(any());
            verify(customerRepository, never()).save(any(Customer.class));
        }

        @Test
        @DisplayName("should reject a new password equal to the current password")
        void shouldRejectSameNewPassword() {
            Customer customer = createCustomer(Role.CUSTOMER);
            PasswordChangeRequest request = createPasswordChangeRequest();

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(passwordEncoder.matches(request.getCurrentPassword(), ENCODED_PASSWORD))
                    .thenReturn(true);
            when(passwordEncoder.matches(request.getNewPassword(), ENCODED_PASSWORD))
                    .thenReturn(true);

            assertThatThrownBy(() -> customerService.changePassword(USERNAME, request))
                    .isInstanceOf(InvalidPasswordException.class)
                    .hasMessage("New password must be different from the current password");

            verify(passwordEncoder, never()).encode(any());
            verify(customerRepository, never()).save(any(Customer.class));
        }
    }

    @Nested
    @DisplayName("Update My Profile")
    class UpdateProfileTests {

        @Test
        @DisplayName("should normalize and save a unique email and contact number")
        void shouldUpdateProfile() {
            Customer customer = createCustomer(Role.CUSTOMER);
            CustomerUpdateRequest request = new CustomerUpdateRequest();
            request.setEmail("  UPDATED@EXAMPLE.COM  ");
            request.setContactNumber("  9123456789  ");

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(customerRepository.findByEmailIgnoreCase("updated@example.com"))
                    .thenReturn(Optional.empty());
            when(customerRepository.findByContactNumber("9123456789"))
                    .thenReturn(Optional.empty());
            when(customerRepository.save(customer)).thenReturn(customer);

            CustomerResponse response =
                    customerService.updateMyProfile(USERNAME, request);

            assertThat(response.getEmail()).isEqualTo("updated@example.com");
            assertThat(response.getContactNumber()).isEqualTo("9123456789");
            assertThat(response.getRole()).isEqualTo(Role.CUSTOMER);
            verify(customerRepository).save(customer);
        }

        @Test
        @DisplayName("should allow keeping the current customer's existing email")
        void shouldAllowCurrentEmail() {
            Customer customer = createCustomer(Role.CUSTOMER);
            CustomerUpdateRequest request = new CustomerUpdateRequest();
            request.setEmail(EMAIL);
            request.setContactNumber(CONTACT_NUMBER);

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(customerRepository.findByEmailIgnoreCase(EMAIL))
                    .thenReturn(Optional.of(customer));
            when(customerRepository.findByContactNumber(CONTACT_NUMBER))
                    .thenReturn(Optional.of(customer));
            when(customerRepository.save(customer)).thenReturn(customer);

            CustomerResponse response =
                    customerService.updateMyProfile(USERNAME, request);

            assertThat(response.getEmail()).isEqualTo(EMAIL);
            verify(customerRepository).save(customer);
        }

        @Test
        @DisplayName("should reject an email owned by another customer")
        void shouldRejectDuplicateEmail() {
            Customer customer = createCustomer(Role.CUSTOMER);
            Customer anotherCustomer = createCustomer(Role.OWNER);
            anotherCustomer.setId(99L);

            CustomerUpdateRequest request = new CustomerUpdateRequest();
            request.setEmail("used@example.com");
            request.setContactNumber("9123456789");

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(customerRepository.findByEmailIgnoreCase("used@example.com"))
                    .thenReturn(Optional.of(anotherCustomer));

            assertThatThrownBy(() -> customerService.updateMyProfile(USERNAME, request))
                    .isInstanceOf(DuplicateCustomerException.class)
                    .hasMessage("Email is already registered: used@example.com");

            verify(customerRepository, never()).save(any(Customer.class));
        }

        @Test
        @DisplayName("should reject a contact number owned by another customer")
        void shouldRejectDuplicateContactNumber() {
            Customer customer = createCustomer(Role.CUSTOMER);
            Customer anotherCustomer = createCustomer(Role.OWNER);
            anotherCustomer.setId(99L);

            CustomerUpdateRequest request = new CustomerUpdateRequest();
            request.setEmail("updated@example.com");
            request.setContactNumber("9123456789");

            when(customerRepository.findByUsernameIgnoreCase(USERNAME))
                    .thenReturn(Optional.of(customer));
            when(customerRepository.findByEmailIgnoreCase("updated@example.com"))
                    .thenReturn(Optional.empty());
            when(customerRepository.findByContactNumber("9123456789"))
                    .thenReturn(Optional.of(anotherCustomer));

            assertThatThrownBy(() -> customerService.updateMyProfile(USERNAME, request))
                    .isInstanceOf(DuplicateCustomerException.class)
                    .hasMessage("Contact number is already registered: 9123456789");

            verify(customerRepository, never()).save(any(Customer.class));
        }
    }

    private CustomerRegistrationRequest createRegistrationRequest(Role role) {
        CustomerRegistrationRequest request = new CustomerRegistrationRequest();
        request.setUsername(USERNAME);
        request.setPassword(RAW_PASSWORD);
        request.setEmail(EMAIL);
        request.setContactNumber(CONTACT_NUMBER);
        request.setRole(role);
        return request;
    }

    private CustomerLoginRequest createLoginRequest() {
        CustomerLoginRequest request = new CustomerLoginRequest();
        request.setUsername(USERNAME);
        request.setPassword(RAW_PASSWORD);
        return request;
    }

    private PasswordChangeRequest createPasswordChangeRequest() {
        PasswordChangeRequest request = new PasswordChangeRequest();
        request.setCurrentPassword(RAW_PASSWORD);
        request.setNewPassword("NewCustomer@456");
        return request;
    }

    private Customer createCustomer(Role role) {
        return Customer.builder()
                .id(CUSTOMER_ID)
                .username(USERNAME)
                .password(ENCODED_PASSWORD)
                .email(EMAIL)
                .contactNumber(CONTACT_NUMBER)
                .role(role)
                .build();
    }
}
