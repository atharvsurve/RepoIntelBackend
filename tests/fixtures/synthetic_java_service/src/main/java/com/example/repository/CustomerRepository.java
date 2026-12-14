package com.example.repository;

import com.example.dto.CustomerResponse;
import java.util.List;

public interface CustomerRepository {
    CustomerResponse save(String username, String passwordHash, String email);

    CustomerResponse findById(Long id);

    List<CustomerResponse> findAll();

    boolean existsByUsernameIgnoreCase(String username);

    boolean existsByEmailIgnoreCase(String email);
}
