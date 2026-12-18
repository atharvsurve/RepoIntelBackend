package com.turfmanagement.turf_service.controller;

import java.time.LocalDate;
import java.util.List;

import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.turfmanagement.turf_service.dto.request.CreateSlotRequest;
import com.turfmanagement.turf_service.dto.request.CreateTurfRequest;
import com.turfmanagement.turf_service.dto.response.TurfResponse;
import com.turfmanagement.turf_service.entity.TurfSlot;
import com.turfmanagement.turf_service.service.TurfService;

import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;

@RestController
@RequestMapping("/api/turfs")
@RequiredArgsConstructor
@SecurityRequirement(
        name = "Bearer Authentication"
)
public class TurfController {

    private final TurfService turfService;

    @PostMapping
    public ResponseEntity<TurfResponse> createTurf(
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long authenticatedUserId,
            @Parameter(hidden = true)
            @RequestHeader("X-User-Roles")
            String roles,

            @Valid
            @RequestBody
            CreateTurfRequest request) {

        TurfResponse response =
                turfService.createTurf(
                        authenticatedUserId,
                        roles,
                        request
                );

        return ResponseEntity
                .status(HttpStatus.CREATED)
                .body(response);
    }

    @GetMapping
    public ResponseEntity<List<TurfResponse>>
    getAllTurfs() {

        return ResponseEntity.ok(
                turfService.getAllTurfs()
        );
    }

    @GetMapping("/search")
    public ResponseEntity<List<TurfResponse>>
    searchByLocation(
            @RequestParam("location")
            String location) {

        return ResponseEntity.ok(
                turfService.searchByLocation(location)
        );
    }

    @GetMapping("/{id}")
    public ResponseEntity<TurfResponse> getTurf(
            @PathVariable("id")
            Long turfId) {

        return ResponseEntity.ok(
                turfService.getTurf(turfId)
        );
    }

    @PutMapping("/{id}")
    public ResponseEntity<TurfResponse> updateTurf(
            @PathVariable("id")
            Long turfId,


            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long authenticatedUserId,
            @Parameter(hidden = true)
            @RequestHeader("X-User-Roles")
            String roles,

            @Valid
            @RequestBody
            CreateTurfRequest request) {

        TurfResponse response =
                turfService.updateTurf(
                        turfId,
                        authenticatedUserId,
                        roles,
                        request
                );

        return ResponseEntity.ok(response);
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<String> deleteTurf(
            @PathVariable("id")
            Long turfId,
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long authenticatedUserId,
            @Parameter(hidden = true)
            @RequestHeader("X-User-Roles")
            String roles) {

        turfService.deleteTurf(
                turfId,
                authenticatedUserId,
                roles
        );

        return ResponseEntity.ok(
                "Turf Deleted Successfully"
        );
    }


    @DeleteMapping("/{turfId}/slots")
    public ResponseEntity<Void> deleteSlotsByDate(
            @PathVariable("turfId")
            Long turfId,

            @RequestParam("slotDate")
            @DateTimeFormat(
                    iso = DateTimeFormat.ISO.DATE
            )
            LocalDate slotDate,

            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long authenticatedUserId,

            @Parameter(hidden = true)
            @RequestHeader("X-User-Roles")
            String roles
    ) {

        turfService.deleteSlotsByTurfAndDate(
                turfId,
                slotDate,
                authenticatedUserId,
                roles
        );

        return ResponseEntity
                .noContent()
                .build();
    }
    @PostMapping("/{turfId}/slots")
    public ResponseEntity<TurfSlot> createSlot(
            @PathVariable("turfId")
            Long turfId,
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long authenticatedUserId,
            @Parameter(hidden = true)
            @RequestHeader("X-User-Roles")
            String roles,

            @Valid
            @RequestBody
            CreateSlotRequest request) {

        TurfSlot slot =
                turfService.createSlot(
                        turfId,
                        authenticatedUserId,
                        roles,
                        request
                );

        return ResponseEntity
                .status(HttpStatus.CREATED)
                .body(slot);
    }

    @GetMapping("/{turfId}/slots")
    public ResponseEntity<List<TurfSlot>>
    getAvailableSlots(
            @PathVariable("turfId")
            Long turfId,

            @RequestParam("date")
            @DateTimeFormat(
                    iso = DateTimeFormat.ISO.DATE
            )
            LocalDate date) {

        List<TurfSlot> slots =
                turfService.getAvailableSlots(
                        turfId,
                        date
                );

        return ResponseEntity.ok(slots);
    }

    @PostMapping("/{turfId}/slots/generate")
    public ResponseEntity<List<TurfSlot>>
    generateSlots(
            @PathVariable("turfId")
            Long turfId,
            @Parameter(hidden = true)
            @RequestHeader("X-Customer-Id")
            Long authenticatedUserId,
            @Parameter(hidden = true)
            @RequestHeader("X-User-Roles")
            String roles,

            @RequestParam("date")
            @DateTimeFormat(
                    iso = DateTimeFormat.ISO.DATE
            )
            LocalDate date) {

        List<TurfSlot> generatedSlots =
                turfService.generateSlotsForDate(
                        turfId,
                        authenticatedUserId,
                        roles,
                        date
                );

        return ResponseEntity.ok(generatedSlots);
    }

    @GetMapping("/{turfId}/slots/number/{slotNumber}")
    public ResponseEntity<TurfSlot> getSlotByNumber(
            @PathVariable("turfId")
            Long turfId,

            @PathVariable("slotNumber")
            Integer slotNumber,

            @RequestParam("date")
            @DateTimeFormat(
                    iso = DateTimeFormat.ISO.DATE
            )
            LocalDate date) {

        TurfSlot slot =
                turfService.getSlotByNumber(
                        turfId,
                        date,
                        slotNumber
                );

        return ResponseEntity.ok(slot);
    }

    @GetMapping("/slots/{slotId}")
    public ResponseEntity<TurfSlot> getSlot(
            @PathVariable("slotId")
            Long slotId) {

        return ResponseEntity.ok(
                turfService.getSlot(slotId)
        );
    }
}