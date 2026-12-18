package com.turfmanagement.turf_service.repository;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;

import com.turfmanagement.turf_service.entity.TurfSlot;

@DataJpaTest
class TurfSlotRepositoryTest {

    @Autowired
    private TurfSlotRepository turfSlotRepository;

    private static final Long TURF_ID = 2L;

    private static final LocalDate SLOT_DATE =
            LocalDate.of(
                    2026,
                    9,
                    15
            );

    private TurfSlot slotTen;

    @BeforeEach
    void setUp() {

        slotTen =
                createSlot(
                        10,
                        LocalTime.of(9, 0),
                        LocalTime.of(10, 0),
                        true
                );
    }

    @Nested
    @DisplayName("Save Turf Slot")
    class SaveTurfSlotTests {

        @Test
        @DisplayName(
                "should save Turf slot successfully"
        )
        void shouldSaveTurfSlot() {

            // Arrange
            // Slot is created in setUp()

            // Act

            TurfSlot savedSlot =
                    turfSlotRepository.save(
                            slotTen
                    );

            // Assert

            assertThat(savedSlot)
                    .isNotNull();

            assertThat(
                    savedSlot.getId()
            ).isNotNull();

            assertThat(
                    savedSlot.getTurfId()
            ).isEqualTo(
                    TURF_ID
            );

            assertThat(
                    savedSlot.getSlotDate()
            ).isEqualTo(
                    SLOT_DATE
            );

            assertThat(
                    savedSlot.getSlotNumber()
            ).isEqualTo(
                    10
            );

            assertThat(
                    savedSlot.getStartTime()
            ).isEqualTo(
                    LocalTime.of(9, 0)
            );

            assertThat(
                    savedSlot.getEndTime()
            ).isEqualTo(
                    LocalTime.of(10, 0)
            );

            assertThat(
                    savedSlot.getAvailable()
            ).isTrue();
        }
    }

    @Nested
    @DisplayName("Check Slot Existence")
    class SlotExistenceTests {

        @Test
        @DisplayName(
                "should return true when slot exists"
        )
        void shouldReturnTrueWhenSlotExists() {

            // Arrange

            turfSlotRepository.save(
                    slotTen
            );

            // Act

            boolean exists =
                    turfSlotRepository
                            .existsByTurfIdAndSlotDateAndSlotNumber(
                                    TURF_ID,
                                    SLOT_DATE,
                                    10
                            );

            // Assert

            assertThat(exists)
                    .isTrue();
        }

        @Test
        @DisplayName(
                "should return false when slot does not exist"
        )
        void shouldReturnFalseWhenSlotDoesNotExist() {

            // Act

            boolean exists =
                    turfSlotRepository
                            .existsByTurfIdAndSlotDateAndSlotNumber(
                                    TURF_ID,
                                    SLOT_DATE,
                                    20
                            );

            // Assert

            assertThat(exists)
                    .isFalse();
        }

        @Test
        @DisplayName(
                "should distinguish slots by date"
        )
        void shouldDistinguishSlotsByDate() {

            // Arrange

            turfSlotRepository.save(
                    slotTen
            );

            LocalDate differentDate =
                    LocalDate.of(
                            2026,
                            9,
                            16
                    );

            // Act

            boolean exists =
                    turfSlotRepository
                            .existsByTurfIdAndSlotDateAndSlotNumber(
                                    TURF_ID,
                                    differentDate,
                                    10
                            );

            // Assert

            assertThat(exists)
                    .isFalse();
        }

        @Test
        @DisplayName(
                "should distinguish slots by Turf ID"
        )
        void shouldDistinguishSlotsByTurfId() {

            // Arrange

            turfSlotRepository.save(
                    slotTen
            );

            // Act

            boolean exists =
                    turfSlotRepository
                            .existsByTurfIdAndSlotDateAndSlotNumber(
                                    99L,
                                    SLOT_DATE,
                                    10
                            );

            // Assert

            assertThat(exists)
                    .isFalse();
        }
    }

    @Nested
    @DisplayName("Find Slot By Number")
    class FindSlotByNumberTests {

        @Test
        @DisplayName(
                "should find slot by Turf, date and slot number"
        )
        void shouldFindSlotByNumber() {

            // Arrange

            TurfSlot savedSlot =
                    turfSlotRepository.save(
                            slotTen
                    );

            // Act

            Optional<TurfSlot> result =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateAndSlotNumber(
                                    TURF_ID,
                                    SLOT_DATE,
                                    10
                            );

            // Assert

            assertThat(result)
                    .isPresent();

            TurfSlot foundSlot =
                    result.get();

            assertThat(
                    foundSlot.getId()
            ).isEqualTo(
                    savedSlot.getId()
            );

            assertThat(
                    foundSlot.getTurfId()
            ).isEqualTo(
                    TURF_ID
            );

            assertThat(
                    foundSlot.getSlotNumber()
            ).isEqualTo(
                    10
            );

            assertThat(
                    foundSlot.getSlotDate()
            ).isEqualTo(
                    SLOT_DATE
            );
        }

        @Test
        @DisplayName(
                "should return empty when slot number does not exist"
        )
        void shouldReturnEmptyWhenSlotDoesNotExist() {

            // Arrange

            turfSlotRepository.save(
                    slotTen
            );

            // Act

            Optional<TurfSlot> result =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateAndSlotNumber(
                                    TURF_ID,
                                    SLOT_DATE,
                                    24
                            );

            // Assert

            assertThat(result)
                    .isEmpty();
        }
    }

    @Nested
    @DisplayName("Find Available Slots")
    class FindAvailableSlotsTests {

        @Test
        @DisplayName(
                "should return only available slots"
        )
        void shouldReturnOnlyAvailableSlots() {

            // Arrange

            TurfSlot availableSlot =
                    createSlot(
                            10,
                            LocalTime.of(9, 0),
                            LocalTime.of(10, 0),
                            true
                    );

            TurfSlot unavailableSlot =
                    createSlot(
                            11,
                            LocalTime.of(10, 0),
                            LocalTime.of(11, 0),
                            false
                    );

            turfSlotRepository.saveAll(
                    List.of(
                            availableSlot,
                            unavailableSlot
                    )
            );

            // Act

            List<TurfSlot> results =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateAndAvailableTrueOrderBySlotNumberAsc(
                                    TURF_ID,
                                    SLOT_DATE
                            );

            // Assert

            assertThat(results)
                    .hasSize(1);

            assertThat(
                    results.get(0)
                            .getSlotNumber()
            ).isEqualTo(
                    10
            );

            assertThat(
                    results.get(0)
                            .getAvailable()
            ).isTrue();
        }

        @Test
        @DisplayName(
                "should return empty list when no slots are available"
        )
        void shouldReturnEmptyWhenNoSlotsAreAvailable() {

            // Arrange

            TurfSlot unavailableSlot =
                    createSlot(
                            10,
                            LocalTime.of(9, 0),
                            LocalTime.of(10, 0),
                            false
                    );

            turfSlotRepository.save(
                    unavailableSlot
            );

            // Act

            List<TurfSlot> results =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateAndAvailableTrueOrderBySlotNumberAsc(
                                    TURF_ID,
                                    SLOT_DATE
                            );

            // Assert

            assertThat(results)
                    .isEmpty();
        }
    }

    @Nested
    @DisplayName("Slot Ordering")
    class SlotOrderingTests {

        @Test
        @DisplayName(
                "should return all slots ordered by slot number"
        )
        void shouldReturnSlotsInAscendingOrder() {

            // Arrange

            TurfSlot slotTwelve =
                    createSlot(
                            12,
                            LocalTime.of(11, 0),
                            LocalTime.of(12, 0),
                            true
                    );

            TurfSlot slotThree =
                    createSlot(
                            3,
                            LocalTime.of(2, 0),
                            LocalTime.of(3, 0),
                            true
                    );

            TurfSlot slotEight =
                    createSlot(
                            8,
                            LocalTime.of(7, 0),
                            LocalTime.of(8, 0),
                            true
                    );

            turfSlotRepository.saveAll(
                    List.of(
                            slotTwelve,
                            slotThree,
                            slotEight
                    )
            );

            // Act

            List<TurfSlot> results =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateOrderBySlotNumberAsc(
                                    TURF_ID,
                                    SLOT_DATE
                            );

            // Assert

            assertThat(results)
                    .hasSize(3);

            assertThat(results)
                    .extracting(
                            TurfSlot::getSlotNumber
                    )
                    .containsExactly(
                            3,
                            8,
                            12
                    );
        }

        @Test
        @DisplayName(
                "should return available slots ordered by slot number"
        )
        void shouldOrderAvailableSlots() {

            // Arrange

            TurfSlot slotTen =
                    createSlot(
                            10,
                            LocalTime.of(9, 0),
                            LocalTime.of(10, 0),
                            true
                    );

            TurfSlot slotTwo =
                    createSlot(
                            2,
                            LocalTime.of(1, 0),
                            LocalTime.of(2, 0),
                            true
                    );

            TurfSlot slotSix =
                    createSlot(
                            6,
                            LocalTime.of(5, 0),
                            LocalTime.of(6, 0),
                            true
                    );

            turfSlotRepository.saveAll(
                    List.of(
                            slotTen,
                            slotTwo,
                            slotSix
                    )
            );

            // Act

            List<TurfSlot> results =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateAndAvailableTrueOrderBySlotNumberAsc(
                                    TURF_ID,
                                    SLOT_DATE
                            );

            // Assert

            assertThat(results)
                    .extracting(
                            TurfSlot::getSlotNumber
                    )
                    .containsExactly(
                            2,
                            6,
                            10
                    );
        }
    }

    @Nested
    @DisplayName("Date and Turf Filtering")
    class FilteringTests {

        @Test
        @DisplayName(
                "should return slots only for requested date"
        )
        void shouldFilterSlotsByDate() {

            // Arrange

            TurfSlot firstDateSlot =
                    createSlot(
                            10,
                            LocalTime.of(9, 0),
                            LocalTime.of(10, 0),
                            true
                    );

            TurfSlot secondDateSlot =
                    createSlot(
                            11,
                            LocalTime.of(10, 0),
                            LocalTime.of(11, 0),
                            true
                    );

            secondDateSlot.setSlotDate(
                    LocalDate.of(
                            2026,
                            9,
                            16
                    )
            );

            turfSlotRepository.saveAll(
                    List.of(
                            firstDateSlot,
                            secondDateSlot
                    )
            );

            // Act

            List<TurfSlot> results =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateOrderBySlotNumberAsc(
                                    TURF_ID,
                                    SLOT_DATE
                            );

            // Assert

            assertThat(results)
                    .hasSize(1);

            assertThat(
                    results.get(0)
                            .getSlotDate()
            ).isEqualTo(
                    SLOT_DATE
            );

            assertThat(
                    results.get(0)
                            .getSlotNumber()
            ).isEqualTo(
                    10
            );
        }

        @Test
        @DisplayName(
                "should return slots only for requested Turf"
        )
        void shouldFilterSlotsByTurfId() {

            // Arrange

            TurfSlot requestedTurfSlot =
                    createSlot(
                            10,
                            LocalTime.of(9, 0),
                            LocalTime.of(10, 0),
                            true
                    );

            TurfSlot anotherTurfSlot =
                    createSlot(
                            11,
                            LocalTime.of(10, 0),
                            LocalTime.of(11, 0),
                            true
                    );

            anotherTurfSlot.setTurfId(
                    99L
            );

            turfSlotRepository.saveAll(
                    List.of(
                            requestedTurfSlot,
                            anotherTurfSlot
                    )
            );

            // Act

            List<TurfSlot> results =
                    turfSlotRepository
                            .findByTurfIdAndSlotDateOrderBySlotNumberAsc(
                                    TURF_ID,
                                    SLOT_DATE
                            );

            // Assert

            assertThat(results)
                    .hasSize(1);

            assertThat(
                    results.get(0)
                            .getTurfId()
            ).isEqualTo(
                    TURF_ID
            );
        }
    }

    private TurfSlot createSlot(
            Integer slotNumber,
            LocalTime startTime,
            LocalTime endTime,
            boolean available) {

        TurfSlot slot =
                new TurfSlot();

        slot.setTurfId(
                TURF_ID
        );

        slot.setSlotDate(
                SLOT_DATE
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

        slot.setAvailable(
                available
        );

        return slot;
    }
}
