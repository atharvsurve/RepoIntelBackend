package com.turfmanagement.turf_service.service;

import java.time.LocalDate;
import java.util.List;

import com.turfmanagement.turf_service.dto.request.CreateSlotRequest;
import com.turfmanagement.turf_service.dto.request.CreateTurfRequest;
import com.turfmanagement.turf_service.dto.response.TurfResponse;
import com.turfmanagement.turf_service.entity.TurfSlot;

public interface TurfService {

    TurfResponse createTurf(
            Long authenticatedUserId,
            String roles,
            CreateTurfRequest request
    );
    void deleteSlotsByTurfAndDate(
            Long turfId,
            LocalDate slotDate,
            Long authenticatedUserId,
            String roles
    );
    List<TurfResponse> getAllTurfs();

    List<TurfResponse> searchByLocation(
            String location
    );

    TurfResponse getTurf(
            Long turfId
    );

    TurfResponse updateTurf(
            Long turfId,
            Long authenticatedUserId,
            String roles,
            CreateTurfRequest request
    );

    void deleteSlotsByTurfAndDate(
            Long turfId,
            LocalDate slotDate
    );

    void deleteTurf(
            Long turfId,
            Long authenticatedUserId,
            String roles
    );

    TurfSlot createSlot(
            Long turfId,
            Long authenticatedUserId,
            String roles,
            CreateSlotRequest request
    );

    List<TurfSlot> getAvailableSlots(
            Long turfId,
            LocalDate date
    );

    List<TurfSlot> generateSlotsForDate(
            Long turfId,
            Long authenticatedUserId,
            String roles,
            LocalDate date
    );

    TurfSlot getSlotByNumber(
            Long turfId,
            LocalDate date,
            Integer slotNumber
    );

    TurfSlot getSlot(
            Long slotId
    );
}