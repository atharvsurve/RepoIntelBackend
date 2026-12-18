package com.turfmanagement.customer.dto;

import com.turfmanagement.customer.enums.Role;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

@Getter
@Setter
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class CustomerResponse {

    private Long id;

    private String username;

    private String email;

    private String contactNumber;

    private Role role;
}