package com.example.customer;

@RestController
@RequestMapping("/api/customers")
public class CustomerController {
    private final CustomerService customerService;

    public CustomerController(CustomerService customerService) {
        this.customerService = customerService;
    }

    /**
     * Registers and creates a new customer account.
     */
    @Operation(summary = "Register a customer", description = "Creates a new customer profile")
    @PostMapping("/register")
    public String registerCustomer(String request) {
        return customerService.registerCustomer(request);
    }

    @PostMapping("/login")
    public String loginCustomer(String request) {
        return customerService.loginCustomer(request);
    }

    @DeleteMapping("/{id}")
    public String deleteCustomerByAdmin(Long customerId) {
        return "deleted:" + customerId;
    }
}
