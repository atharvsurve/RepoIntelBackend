package com.turfmanagement.turf_service.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

import com.turfmanagement.turf_service.dto.request.CreateSlotRequest;
import com.turfmanagement.turf_service.dto.request.CreateTurfRequest;
import com.turfmanagement.turf_service.dto.response.TurfResponse;
import com.turfmanagement.turf_service.entity.TurfSlot;
import com.turfmanagement.turf_service.enums.TurfStatus;
import com.turfmanagement.turf_service.service.TurfService;

@ExtendWith(MockitoExtension.class)
class TurfControllerTest {

    @Mock
    private TurfService turfService;

    private TurfController turfController;

    private TurfResponse turfResponse;

    private static final Long OWNER_ID = 10L;
    private static final Long TURF_ID = 2L;

    private static final String OWNER_ROLE =
            "ROLE_OWNER";

    private static final LocalDate SLOT_DATE =
            LocalDate.of(
                    2026,
                    9,
                    15
            );

    @BeforeEach
    void setUp() {

        turfController =
                new TurfController(
                        turfService
                );

        turfResponse =
                new TurfResponse();

        turfResponse.setId(
                TURF_ID
        );

        turfResponse.setName(
                "Owner Test Arena"
        );

        turfResponse.setLocation(
                "Chennai"
        );

        turfResponse.setSportType(
                "FOOTBALL"
        );

        turfResponse.setPricePerHour(
                1800.0
        );

        turfResponse.setOwnerId(
                OWNER_ID
        );

        turfResponse.setStatus(
                TurfStatus.ACTIVE
        );
    }

    @Nested
    @DisplayName("Create Turf")
    class CreateTurfTests {

        @Test
        @DisplayName(
                "should return 201 when Turf is created"
        )
        void shouldCreateTurf() {

            // Arrange

            CreateTurfRequest request =
                    createTurfRequest();

            when(
                    turfService.createTurf(
                            OWNER_ID,
                            OWNER_ROLE,
                            request
                    )
            ).thenReturn(
                    turfResponse
            );

            // Act

            ResponseEntity<TurfResponse> response =
                    turfController.createTurf(
                            OWNER_ID,
                            OWNER_ROLE,
                            request
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.CREATED
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody().getId()
            ).isEqualTo(
                    TURF_ID
            );

            assertThat(
                    response.getBody().getOwnerId()
            ).isEqualTo(
                    OWNER_ID
            );

            assertThat(
                    response.getBody().getName()
            ).isEqualTo(
                    "Owner Test Arena"
            );

            verify(
                    turfService
            ).createTurf(
                    OWNER_ID,
                    OWNER_ROLE,
                    request
            );
        }
    }

    @Nested
    @DisplayName("Get Turf")
    class GetTurfTests {

        @Test
        @DisplayName(
                "should return 200 and Turf"
        )
        void shouldGetTurf() {

            // Arrange

            when(
                    turfService.getTurf(
                            TURF_ID
                    )
            ).thenReturn(
                    turfResponse
            );

            // Act

            ResponseEntity<TurfResponse> response =
                    turfController.getTurf(
                            TURF_ID
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody().getId()
            ).isEqualTo(
                    TURF_ID
            );

            assertThat(
                    response.getBody().getName()
            ).isEqualTo(
                    "Owner Test Arena"
            );

            verify(
                    turfService
            ).getTurf(
                    TURF_ID
            );
        }

        @Test
        @DisplayName(
                "should return all Turfs"
        )
        void shouldGetAllTurfs() {

            // Arrange

            when(
                    turfService.getAllTurfs()
            ).thenReturn(
                    List.of(turfResponse)
            );

            // Act

            ResponseEntity<List<TurfResponse>> response =
                    turfController.getAllTurfs();

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            )
                    .isNotNull()
                    .hasSize(1);

            assertThat(
                    response.getBody()
                            .get(0)
                            .getId()
            ).isEqualTo(
                    TURF_ID
            );

            verify(
                    turfService
            ).getAllTurfs();
        }
    }

    @Nested
    @DisplayName("Search Turf")
    class SearchTurfTests {

        @Test
        @DisplayName(
                "should return Turfs for location"
        )
        void shouldSearchByLocation() {

            // Arrange

            String location =
                    "Chennai";

            when(
                    turfService.searchByLocation(
                            location
                    )
            ).thenReturn(
                    List.of(turfResponse)
            );

            // Act

            ResponseEntity<List<TurfResponse>> response =
                    turfController.searchByLocation(
                            location
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            )
                    .isNotNull()
                    .hasSize(1);

            assertThat(
                    response.getBody()
                            .get(0)
                            .getLocation()
            ).isEqualTo(
                    "Chennai"
            );

            verify(
                    turfService
            ).searchByLocation(
                    location
            );
        }
    }

    @Nested
    @DisplayName("Update Turf")
    class UpdateTurfTests {

        @Test
        @DisplayName(
                "should return 200 when Turf is updated"
        )
        void shouldUpdateTurf() {

            // Arrange

            CreateTurfRequest request =
                    createTurfRequest();

            request.setName(
                    "Owner Test Arena Updated"
            );

            request.setPricePerHour(
                    2000.0
            );

            TurfResponse updatedResponse =
                    new TurfResponse();

            updatedResponse.setId(
                    TURF_ID
            );

            updatedResponse.setOwnerId(
                    OWNER_ID
            );

            updatedResponse.setName(
                    "Owner Test Arena Updated"
            );

            updatedResponse.setLocation(
                    "Chennai"
            );

            updatedResponse.setSportType(
                    "FOOTBALL"
            );

            updatedResponse.setPricePerHour(
                    2000.0
            );

            updatedResponse.setStatus(
                    TurfStatus.ACTIVE
            );

            when(
                    turfService.updateTurf(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE,
                            request
                    )
            ).thenReturn(
                    updatedResponse
            );

            // Act

            ResponseEntity<TurfResponse> response =
                    turfController.updateTurf(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE,
                            request
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody()
                            .getName()
            ).isEqualTo(
                    "Owner Test Arena Updated"
            );

            assertThat(
                    response.getBody()
                            .getPricePerHour()
            ).isEqualTo(
                    2000.0
            );

            assertThat(
                    response.getBody()
                            .getOwnerId()
            ).isEqualTo(
                    OWNER_ID
            );

            verify(
                    turfService
            ).updateTurf(
                    TURF_ID,
                    OWNER_ID,
                    OWNER_ROLE,
                    request
            );
        }
    }

    @Nested
    @DisplayName("Delete Turf")
    class DeleteTurfTests {

        @Test
        @DisplayName(
                "should return 200 when Turf is deleted"
        )
        void shouldDeleteTurf() {

            // Act

            ResponseEntity<String> response =
                    turfController.deleteTurf(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isEqualTo(
                    "Turf Deleted Successfully"
            );

            verify(
                    turfService
            ).deleteTurf(
                    TURF_ID,
                    OWNER_ID,
                    OWNER_ROLE
            );
        }
    }

    @Nested
    @DisplayName("Create Slot")
    class CreateSlotTests {

        @Test
        @DisplayName(
                "should return 201 when slot is created"
        )
        void shouldCreateSlot() {

            // Arrange

            CreateSlotRequest request =
                    createSlotRequest();

            TurfSlot slot =
                    createTurfSlot();

            when(
                    turfService.createSlot(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE,
                            request
                    )
            ).thenReturn(
                    slot
            );

            // Act

            ResponseEntity<TurfSlot> response =
                    turfController.createSlot(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE,
                            request
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.CREATED
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody()
                            .getTurfId()
            ).isEqualTo(
                    TURF_ID
            );

            assertThat(
                    response.getBody()
                            .getSlotNumber()
            ).isEqualTo(
                    10
            );

            verify(
                    turfService
            ).createSlot(
                    TURF_ID,
                    OWNER_ID,
                    OWNER_ROLE,
                    request
            );
        }
    }

    @Nested
    @DisplayName("Generate Slots")
    class GenerateSlotsTests {

        @Test
        @DisplayName(
                "should return generated slots"
        )
        void shouldGenerateSlots() {

            // Arrange

            TurfSlot slot =
                    createTurfSlot();

            when(
                    turfService.generateSlotsForDate(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE,
                            SLOT_DATE
                    )
            ).thenReturn(
                    List.of(slot)
            );

            // Act

            ResponseEntity<List<TurfSlot>> response =
                    turfController.generateSlots(
                            TURF_ID,
                            OWNER_ID,
                            OWNER_ROLE,
                            SLOT_DATE
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            )
                    .isNotNull()
                    .hasSize(1);

            assertThat(
                    response.getBody()
                            .get(0)
                            .getSlotNumber()
            ).isEqualTo(
                    10
            );

            verify(
                    turfService
            ).generateSlotsForDate(
                    TURF_ID,
                    OWNER_ID,
                    OWNER_ROLE,
                    SLOT_DATE
            );
        }
    }

    @Nested
    @DisplayName("Get Available Slots")
    class GetAvailableSlotsTests {

        @Test
        @DisplayName(
                "should return available slots"
        )
        void shouldGetAvailableSlots() {

            // Arrange

            TurfSlot slot =
                    createTurfSlot();

            when(
                    turfService.getAvailableSlots(
                            TURF_ID,
                            SLOT_DATE
                    )
            ).thenReturn(
                    List.of(slot)
            );

            // Act

            ResponseEntity<List<TurfSlot>> response =
                    turfController.getAvailableSlots(
                            TURF_ID,
                            SLOT_DATE
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            )
                    .isNotNull()
                    .hasSize(1);

            assertThat(
                    response.getBody()
                            .get(0)
                            .getTurfId()
            ).isEqualTo(
                    TURF_ID
            );

            assertThat(
                    response.getBody()
                            .get(0)
                            .getSlotNumber()
            ).isEqualTo(
                    10
            );

            verify(
                    turfService
            ).getAvailableSlots(
                    TURF_ID,
                    SLOT_DATE
            );
        }
    }

    @Nested
    @DisplayName("Get Slot By Number")
    class GetSlotByNumberTests {

        @Test
        @DisplayName(
                "should return slot using slot number"
        )
        void shouldGetSlotByNumber() {

            // Arrange

            Integer slotNumber =
                    10;

            TurfSlot slot =
                    createTurfSlot();

            when(
                    turfService.getSlotByNumber(
                            TURF_ID,
                            SLOT_DATE,
                            slotNumber
                    )
            ).thenReturn(
                    slot
            );

            // Act

            ResponseEntity<TurfSlot> response =
                    turfController.getSlotByNumber(
                            TURF_ID,
                            slotNumber,
                            SLOT_DATE
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody()
                            .getSlotNumber()
            ).isEqualTo(
                    slotNumber
            );

            assertThat(
                    response.getBody()
                            .getSlotDate()
            ).isEqualTo(
                    SLOT_DATE
            );

            verify(
                    turfService
            ).getSlotByNumber(
                    TURF_ID,
                    SLOT_DATE,
                    slotNumber
            );
        }
    }

    @Nested
    @DisplayName("Get Slot")
    class GetSlotTests {

        @Test
        @DisplayName(
                "should return slot using database ID"
        )
        void shouldGetSlot() {

            // Arrange

            Long slotId =
                    100L;

            TurfSlot slot =
                    createTurfSlot();

            when(
                    turfService.getSlot(
                            slotId
                    )
            ).thenReturn(
                    slot
            );

            // Act

            ResponseEntity<TurfSlot> response =
                    turfController.getSlot(
                            slotId
                    );

            // Assert

            assertThat(
                    response.getStatusCode()
            ).isEqualTo(
                    HttpStatus.OK
            );

            assertThat(
                    response.getBody()
            ).isNotNull();

            assertThat(
                    response.getBody()
                            .getTurfId()
            ).isEqualTo(
                    TURF_ID
            );

            verify(
                    turfService
            ).getSlot(
                    slotId
            );
        }
    }

    /*
     * Test-data factory for Turf requests.
     *
     * Keeping this in one place prevents every test
     * from repeating the same setup.
     */
    private CreateTurfRequest createTurfRequest() {

        CreateTurfRequest request =
                new CreateTurfRequest();

        request.setName(
                "Owner Test Arena"
        );

        request.setLocation(
                "Chennai"
        );

        request.setSportType(
                "FOOTBALL"
        );

        request.setPricePerHour(
                1800.0
        );

        return request;
    }

    /*
     * Test-data factory for manual slot creation.
     */
    private CreateSlotRequest createSlotRequest() {

        CreateSlotRequest request =
                new CreateSlotRequest();

        request.setSlotDate(
                SLOT_DATE
        );

        request.setSlotNumber(
                10
        );

        request.setStartTime(
                LocalTime.of(
                        9,
                        0
                )
        );

        request.setEndTime(
                LocalTime.of(
                        10,
                        0
                )
        );

        return request;
    }

    /*
     * Test-data factory for TurfSlot.
     */
    private TurfSlot createTurfSlot() {

        TurfSlot slot =
                new TurfSlot();

        slot.setTurfId(
                TURF_ID
        );

        slot.setSlotDate(
                SLOT_DATE
        );

        slot.setSlotNumber(
                10
        );

        slot.setStartTime(
                LocalTime.of(
                        9,
                        0
                )
        );

        slot.setEndTime(
                LocalTime.of(
                        10,
                        0
                )
        );

        slot.setAvailable(
                true
        );

        return slot;
    }
}
