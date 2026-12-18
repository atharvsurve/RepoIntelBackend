package com.turfmanagement.customer.repository;

import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;

import com.turfmanagement.customer.entity.Customer;

public interface CustomerRepository extends JpaRepository<Customer, Long>{

	Optional<Customer> findByUsernameIgnoreCase(String username);
	
	Optional<Customer> findByEmailIgnoreCase(String email);
	
	Optional<Customer> findByContactNumber(String contactNumber);
	
	boolean existsByUsernameIgnoreCase(String username);
	
	boolean existsByEmailIgnoreCase(String email);
	
	boolean existsByContactNumber(String contactNumber);
	
		
}
