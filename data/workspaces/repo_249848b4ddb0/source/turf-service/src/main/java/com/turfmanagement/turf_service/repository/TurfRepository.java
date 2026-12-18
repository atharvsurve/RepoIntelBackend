package com.turfmanagement.turf_service.repository;

import java.util.List;

import org.springframework.data.jpa.repository.JpaRepository;

import com.turfmanagement.turf_service.entity.Turf;

public interface TurfRepository
extends JpaRepository<Turf, Long> {

List<Turf> findByLocationIgnoreCase(
    String location);
}
