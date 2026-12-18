package com.turfmanagement.turf_service.service.impl;

import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.turfmanagement.turf_service.dto.request.CreateSlotRequest;
import com.turfmanagement.turf_service.dto.request.CreateTurfRequest;
import com.turfmanagement.turf_service.dto.response.TurfResponse;
import com.turfmanagement.turf_service.entity.Turf;
import com.turfmanagement.turf_service.entity.TurfSlot;
import com.turfmanagement.turf_service.enums.TurfStatus;
import com.turfmanagement.turf_service.exception.SlotNotFoundException;
import com.turfmanagement.turf_service.exception.TurfAccessDeniedException;
import com.turfmanagement.turf_service.exception.TurfNotFoundException;
import com.turfmanagement.turf_service.repository.TurfRepository;
import com.turfmanagement.turf_service.repository.TurfSlotRepository;
import com.turfmanagement.turf_service.service.TurfService;

import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class TurfServiceImpl implements TurfService {

    private static final String ROLE_OWNER =
            "ROLE_OWNER";

    private static final String ROLE_ADMIN =
            "ROLE_ADMIN";

    private final TurfRepository turfRepository;

    private final TurfSlotRepository turfSlotRepository;

    @Override
    @Transactional
    public TurfResponse createTurf(
            Long authenticatedUserId,
            String roles,
            CreateTurfRequest request) {

        validateAuthenticatedUserId(
                authenticatedUserId
        );

        boolean owner =
                hasRole(
                        roles,
                        ROLE_OWNER
                );

        boolean administrator =
                hasRole(
                        roles,
                        ROLE_ADMIN
                );

        if (!owner && !administrator) {

            throw new TurfAccessDeniedException(
                    "Only an owner or administrator can create a Turf"
            );
        }

        Turf turf = new Turf();

        turf.setName(
                request.getName()
        );

        turf.setLocation(
                request.getLocation()
        );

        turf.setSportType(
                request.getSportType()
        );

        turf.setPricePerHour(
                request.getPricePerHour()
        );

        /*
         * Do not trust ownerId from the request body.
         *
         * The Turf belongs to the authenticated OWNER
         * who created it.
         *
         * In the current design, an ADMIN-created Turf
         * is also assigned to the authenticated ADMIN ID.
         * A separate admin endpoint can be introduced later
         * if administrators need to assign another owner.
         */
        turf.setOwnerId(
                authenticatedUserId
        );

        turf.setStatus(
                TurfStatus.ACTIVE
        );

        Turf savedTurf =
                turfRepository.save(turf);

        return mapToResponse(savedTurf);
    }

    @Override
    @Transactional(readOnly = true)
    public List<TurfResponse> getAllTurfs() {

        return turfRepository.findAll()
                .stream()
                .map(this::mapToResponse)
                .toList();
    }

    @Override
    @Transactional(readOnly = true)
    public List<TurfResponse> searchByLocation(
            String location) {

        if (location == null
                || location.isBlank()) {

            throw new IllegalArgumentException(
                    "Location is required"
            );
        }

        String normalizedLocation =
                location.trim();

        return turfRepository
                .findByLocationIgnoreCase(
                        normalizedLocation
                )
                .stream()
                .map(this::mapToResponse)
                .toList();
    }

    @Override
    @Transactional(readOnly = true)
    public TurfResponse getTurf(
            Long turfId) {

        Turf turf =
                findTurfById(turfId);

        return mapToResponse(turf);
    }

    @Override
    @Transactional
    public TurfResponse updateTurf(
            Long turfId,
            Long authenticatedUserId,
            String roles,
            CreateTurfRequest request) {

        Turf turf =
                findTurfById(turfId);

        verifyTurfManagementPermission(
                turf,
                authenticatedUserId,
                roles
        );

        turf.setName(
                request.getName()
        );

        turf.setLocation(
                request.getLocation()
        );

        turf.setSportType(
                request.getSportType()
        );

        turf.setPricePerHour(
                request.getPricePerHour()
        );

        /*
         * Do not update ownerId here.
         *
         * An OWNER must not transfer ownership by sending
         * another owner ID in the request body.
         */
        Turf updatedTurf =
                turfRepository.save(turf);

        return mapToResponse(updatedTurf);
    }

    @Override
    @Transactional
    public void deleteTurf(
            Long turfId,
            Long authenticatedUserId,
            String roles) {

        Turf turf =
                findTurfById(turfId);

        verifyTurfManagementPermission(
                turf,
                authenticatedUserId,
                roles
        );

        /*
         * This performs a hard deletion because that was
         * the behavior in the existing implementation.
         *
         * For production systems, setting the status to
         * INACTIVE is often safer than deleting the row.
         */
        turfRepository.delete(turf);
    }

    @Override
    @Transactional
    public TurfSlot createSlot(
            Long turfId,
            Long authenticatedUserId,
            String roles,
            CreateSlotRequest request) {

        Turf turf =
                findTurfById(turfId);

        verifyTurfManagementPermission(
                turf,
                authenticatedUserId,
                roles
        );

        verifyTurfIsActive(turf);

        validateSlotRequest(request);

        boolean slotAlreadyExists =
                turfSlotRepository
                        .existsByTurfIdAndSlotDateAndSlotNumber(
                                turfId,
                                request.getSlotDate(),
                                request.getSlotNumber()
                        );

        if (slotAlreadyExists) {

            throw new IllegalArgumentException(
                    "Slot number "
                            + request.getSlotNumber()
                            + " already exists for Turf "
                            + turfId
                            + " on "
                            + request.getSlotDate()
            );
        }

        TurfSlot slot = new TurfSlot();

        slot.setTurfId(
                turfId
        );

        slot.setSlotDate(
                request.getSlotDate()
        );

        slot.setSlotNumber(
                request.getSlotNumber()
        );

        slot.setStartTime(
                request.getStartTime()
        );

        slot.setEndTime(
                request.getEndTime()
        );

        slot.setAvailable(true);

        return turfSlotRepository.save(slot);
    }

    @Override
    @Transactional(readOnly = true)
    public List<TurfSlot> getAvailableSlots(
            Long turfId,
            LocalDate date) {

        Turf turf =
                findTurfById(turfId);

        verifyTurfIsActive(turf);

        validateDateForReading(date);

        return turfSlotRepository
                .findByTurfIdAndSlotDateAndAvailableTrueOrderBySlotNumberAsc(
                        turfId,
                        date
                );
    }

    @Override
    @Transactional
    public List<TurfSlot> generateSlotsForDate(
            Long turfId,
            Long authenticatedUserId,
            String roles,
            LocalDate date) {

        Turf turf =
                findTurfById(turfId);

        verifyTurfManagementPermission(
                turf,
                authenticatedUserId,
                roles
        );

        verifyTurfIsActive(turf);

        validateDateForCreation(date);

        for (int slotNumber = 1;
             slotNumber <= 24;
             slotNumber++) {

            boolean slotAlreadyExists =
                    turfSlotRepository
                            .existsByTurfIdAndSlotDateAndSlotNumber(
                                    turfId,
                                    date,
                                    slotNumber
                            );

            if (slotAlreadyExists) {
                continue;
            }

            int startHour =
                    slotNumber - 1;

            LocalTime startTime =
                    LocalTime.of(
                            startHour,
                            0
                    );

            /*
             * For slot 24:
             *
             * startTime = 23:00
             * endTime   = 00:00
             */
            LocalTime endTime =
                    startTime.plusHours(1);

            TurfSlot slot =
                    new TurfSlot();

            slot.setTurfId(
                    turfId
            );

            slot.setSlotDate(
                    date
            );

            slot.setSlotNumber(
                    slotNumber
            );

            slot.setStartTime(
                    startTime
            );

            slot.setEndTime(
                    endTime
            );

            slot.setAvailable(true);

            turfSlotRepository.save(slot);
        }

        return turfSlotRepository
                .findByTurfIdAndSlotDateOrderBySlotNumberAsc(
                        turfId,
                        date
                );
    }

    @Override
    @Transactional(readOnly = true)
    public TurfSlot getSlotByNumber(
            Long turfId,
            LocalDate date,
            Integer slotNumber) {

        findTurfById(turfId);

        validateDateForReading(date);

        if (slotNumber == null) {

            throw new IllegalArgumentException(
                    "Slot number is required"
            );
        }

        if (slotNumber < 1
                || slotNumber > 24) {

            throw new IllegalArgumentException(
                    "Slot number must be between 1 and 24"
            );
        }

        return turfSlotRepository
                .findByTurfIdAndSlotDateAndSlotNumber(
                        turfId,
                        date,
                        slotNumber
                )
                .orElseThrow(() ->
                        new SlotNotFoundException(
                                "Slot number "
                                        + slotNumber
                                        + " not found for Turf "
                                        + turfId
                                        + " on "
                                        + date
                        )
                );
    }

    @Override
    @Transactional(readOnly = true)
    public TurfSlot getSlot(
            Long slotId) {

        if (slotId == null) {

            throw new IllegalArgumentException(
                    "Slot ID is required"
            );
        }

        return turfSlotRepository
                .findById(slotId)
                .orElseThrow(() ->
                        new SlotNotFoundException(
                                "Slot not found with id: "
                                        + slotId
                        )
                );
    }

    /*
     * Finds a Turf or throws a consistent exception.
     */
    private Turf findTurfById(
            Long turfId) {

        if (turfId == null) {

            throw new IllegalArgumentException(
                    "Turf ID is required"
            );
        }

        return turfRepository
                .findById(turfId)
                .orElseThrow(() ->
                        new TurfNotFoundException(
                                "Turf not found with id: "
                                        + turfId
                        )
                );
    }

    /*
     * Allows administrators to manage any Turf.
     *
     * Allows owners to manage only Turfs that belong
     * to the authenticated owner.
     */
    private void verifyTurfManagementPermission(
            Turf turf,
            Long authenticatedUserId,
            String roles) {

        validateAuthenticatedUserId(
                authenticatedUserId
        );

        if (hasRole(
                roles,
                ROLE_ADMIN
        )) {

            return;
        }

        if (!hasRole(
                roles,
                ROLE_OWNER
        )) {

            throw new TurfAccessDeniedException(
                    "Only an owner or administrator can manage a Turf"
            );
        }

        if (turf.getOwnerId() == null
                || !turf.getOwnerId()
                .equals(authenticatedUserId)) {

            throw new TurfAccessDeniedException(
                    "You cannot manage another owner's Turf"
            );
        }
    }

    /*
     * Supports a roles header such as:
     *
     * ROLE_OWNER
     * [ROLE_OWNER]
     * ROLE_OWNER,ROLE_CUSTOMER
     *
     * The Gateway remains the primary role enforcement layer.
     * This service check provides defense in depth.
     */
    private boolean hasRole(
            String roles,
            String requiredRole) {

        if (roles == null
                || roles.isBlank()) {

            return false;
        }

        String normalizedRoles =
                roles.replace("[", "")
                        .replace("]", "")
                        .replace("\"", "")
                        .replace(" ", "");

        String[] roleValues =
                normalizedRoles.split(",");

        for (String roleValue : roleValues) {

            if (requiredRole.equalsIgnoreCase(
                    roleValue
            )) {

                return true;
            }
        }

        return false;
    }

    private void validateAuthenticatedUserId(
            Long authenticatedUserId) {

        if (authenticatedUserId == null) {

            throw new TurfAccessDeniedException(
                    "Authenticated user ID is required"
            );
        }
    }

    private void verifyTurfIsActive(
            Turf turf) {

        if (turf.getStatus()
                != TurfStatus.ACTIVE) {

            throw new IllegalStateException(
                    "Turf is not active"
            );
        }
    }

    private void validateDateForReading(
            LocalDate date) {

        if (date == null) {

            throw new IllegalArgumentException(
                    "Date is required"
            );
        }
    }

    private void validateDateForCreation(
            LocalDate date) {

        if (date == null) {

            throw new IllegalArgumentException(
                    "Slot date is required"
            );
        }

        if (date.isBefore(
                LocalDate.now(ZoneId.of("Asia/Kolkata"))
        )) {

            throw new IllegalArgumentException(
                    "Cannot create slots for a past date"
            );
        }
    }

    private void validateSlotRequest(
            CreateSlotRequest request) {

        if (request == null) {

            throw new IllegalArgumentException(
                    "Slot request is required"
            );
        }

        validateDateForCreation(
                request.getSlotDate()
        );

        if (request.getSlotNumber() == null) {

            throw new IllegalArgumentException(
                    "Slot number is required"
            );
        }

        if (request.getSlotNumber() < 1
                || request.getSlotNumber() > 24) {

            throw new IllegalArgumentException(
                    "Slot number must be between 1 and 24"
            );
        }

        if (request.getStartTime() == null) {

            throw new IllegalArgumentException(
                    "Start time is required"
            );
        }

        if (request.getEndTime() == null) {

            throw new IllegalArgumentException(
                    "End time is required"
            );
        }

        LocalTime expectedStartTime =
                LocalTime.of(
                        request.getSlotNumber() - 1,
                        0
                );

        LocalTime expectedEndTime =
                expectedStartTime.plusHours(1);

        if (!request.getStartTime()
                .equals(expectedStartTime)) {

            throw new IllegalArgumentException(
                    "Invalid start time for slot number "
                            + request.getSlotNumber()
                            + ". Expected: "
                            + expectedStartTime
            );
        }

        if (!request.getEndTime()
                .equals(expectedEndTime)) {

            throw new IllegalArgumentException(
                    "Invalid end time for slot number "
                            + request.getSlotNumber()
                            + ". Expected: "
                            + expectedEndTime
            );
        }
    }


    @Override
    @Transactional
    public void deleteSlotsByTurfAndDate(
            Long turfId,
            LocalDate slotDate,
            Long authenticatedUserId,
            String roles
    ) {

        Turf turf = findTurfById(turfId);

        verifyTurfManagementPermission(
                turf,
                authenticatedUserId,
                roles
        );

        if (slotDate == null) {
            throw new IllegalArgumentException(
                    "Slot date is required"
            );
        }

        turfSlotRepository
                .deleteByTurfIdAndSlotDate(
                        turfId,
                        slotDate
                );
    }
    @Override
    public void deleteSlotsByTurfAndDate(
            Long turfId,
            LocalDate slotDate
    ) {
        turfSlotRepository
                .deleteByTurfIdAndSlotDate(
                        turfId,
                        slotDate
                );
    }

    private TurfResponse mapToResponse(
            Turf turf) {

        TurfResponse response =
                new TurfResponse();

        response.setId(
                turf.getId()
        );

        response.setName(
                turf.getName()
        );

        response.setLocation(
                turf.getLocation()
        );

        response.setSportType(
                turf.getSportType()
        );

        response.setPricePerHour(
                turf.getPricePerHour()
        );

        response.setOwnerId(
                turf.getOwnerId()
        );

        response.setStatus(
                turf.getStatus()
        );

        return response;
    }
}