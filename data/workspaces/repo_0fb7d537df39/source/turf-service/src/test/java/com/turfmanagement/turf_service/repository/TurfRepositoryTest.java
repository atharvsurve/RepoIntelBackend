package com.turfmanagement.turf_service.repository;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest;

import com.turfmanagement.turf_service.entity.Turf;
import com.turfmanagement.turf_service.enums.TurfStatus;

@DataJpaTest
class TurfRepositoryTest {

    @Autowired
    private TurfRepository turfRepository;

    private Turf turf;

    @BeforeEach
    void setUp() {

        turf = new Turf();

        turf.setName(
                "Owner Test Arena"
        );

        turf.setLocation(
                "Chennai"
        );

        turf.setSportType(
                "FOOTBALL"
        );

        turf.setPricePerHour(
                1800.0
        );

        turf.setOwnerId(
                10L
        );

        turf.setStatus(
                TurfStatus.ACTIVE
        );
    }

    @Nested
    @DisplayName("Save Turf")
    class SaveTurfTests {

        @Test
        @DisplayName(
                "should save Turf successfully"
        )
        void shouldSaveTurf() {

            // Arrange
            // Turf is prepared in setUp()

            // Act

            Turf savedTurf =
                    turfRepository.save(turf);

            // Assert

            assertThat(
                    savedTurf
            ).isNotNull();

            assertThat(
                    savedTurf.getId()
            ).isNotNull();

            assertThat(
                    savedTurf.getName()
            ).isEqualTo(
                    "Owner Test Arena"
            );

            assertThat(
                    savedTurf.getLocation()
            ).isEqualTo(
                    "Chennai"
            );

            assertThat(
                    savedTurf.getOwnerId()
            ).isEqualTo(
                    10L
            );

            assertThat(
                    savedTurf.getStatus()
            ).isEqualTo(
                    TurfStatus.ACTIVE
            );
        }
    }

    @Nested
    @DisplayName("Find Turf By ID")
    class FindByIdTests {

        @Test
        @DisplayName(
                "should return Turf when ID exists"
        )
        void shouldFindTurfById() {

            // Arrange

            Turf savedTurf =
                    turfRepository.save(turf);

            Long turfId =
                    savedTurf.getId();

            // Act

            Optional<Turf> result =
                    turfRepository.findById(
                            turfId
                    );

            // Assert

            assertThat(
                    result
            ).isPresent();

            Turf foundTurf =
                    result.get();

            assertThat(
                    foundTurf.getId()
            ).isEqualTo(
                    turfId
            );

            assertThat(
                    foundTurf.getName()
            ).isEqualTo(
                    "Owner Test Arena"
            );

            assertThat(
                    foundTurf.getOwnerId()
            ).isEqualTo(
                    10L
            );
        }

        @Test
        @DisplayName(
                "should return empty when Turf ID does not exist"
        )
        void shouldReturnEmptyForUnknownId() {

            // Act

            Optional<Turf> result =
                    turfRepository.findById(
                            999999L
                    );

            // Assert

            assertThat(
                    result
            ).isEmpty();
        }
    }

    @Nested
    @DisplayName("Find All Turfs")
    class FindAllTests {

        @Test
        @DisplayName(
                "should return all saved Turfs"
        )
        void shouldReturnAllTurfs() {

            // Arrange

            turfRepository.save(turf);

            Turf secondTurf =
                    new Turf();

            secondTurf.setName(
                    "Second Football Arena"
            );

            secondTurf.setLocation(
                    "Bangalore"
            );

            secondTurf.setSportType(
                    "FOOTBALL"
            );

            secondTurf.setPricePerHour(
                    2000.0
            );

            secondTurf.setOwnerId(
                    11L
            );

            secondTurf.setStatus(
                    TurfStatus.ACTIVE
            );

            turfRepository.save(
                    secondTurf
            );

            // Act

            List<Turf> results =
                    turfRepository.findAll();

            // Assert

            assertThat(
                    results
            ).hasSize(2);

            assertThat(
                    results
            )
                    .extracting(
                            Turf::getName
                    )
                    .containsExactlyInAnyOrder(
                            "Owner Test Arena",
                            "Second Football Arena"
                    );
        }
    }

    @Nested
    @DisplayName("Search Turf By Location")
    class SearchByLocationTests {

        @Test
        @DisplayName(
                "should find Turf by exact location"
        )
        void shouldFindByExactLocation() {

            // Arrange

            turfRepository.save(turf);

            // Act

            List<Turf> results =
                    turfRepository
                            .findByLocationIgnoreCase(
                                    "Chennai"
                            );

            // Assert

            assertThat(
                    results
            ).hasSize(1);

            assertThat(
                    results.get(0)
                            .getName()
            ).isEqualTo(
                    "Owner Test Arena"
            );

            assertThat(
                    results.get(0)
                            .getLocation()
            ).isEqualTo(
                    "Chennai"
            );
        }

        @Test
        @DisplayName(
                "should search location ignoring case"
        )
        void shouldIgnoreLocationCase() {

            // Arrange

            turfRepository.save(turf);

            // Act

            List<Turf> results =
                    turfRepository
                            .findByLocationIgnoreCase(
                                    "chennai"
                            );

            // Assert

            assertThat(
                    results
            ).hasSize(1);

            assertThat(
                    results.get(0)
                            .getLocation()
            ).isEqualTo(
                    "Chennai"
            );
        }

        @Test
        @DisplayName(
                "should return multiple Turfs "
                        + "in the same location"
        )
        void shouldReturnMultipleTurfsInLocation() {

            // Arrange

            turfRepository.save(
                    turf
            );

            Turf secondTurf =
                    new Turf();

            secondTurf.setName(
                    "Chennai Cricket Ground"
            );

            secondTurf.setLocation(
                    "Chennai"
            );

            secondTurf.setSportType(
                    "CRICKET"
            );

            secondTurf.setPricePerHour(
                    2500.0
            );

            secondTurf.setOwnerId(
                    11L
            );

            secondTurf.setStatus(
                    TurfStatus.ACTIVE
            );

            turfRepository.save(
                    secondTurf
            );

            // Act

            List<Turf> results =
                    turfRepository
                            .findByLocationIgnoreCase(
                                    "CHENNAI"
                            );

            // Assert

            assertThat(
                    results
            ).hasSize(2);

            assertThat(
                    results
            )
                    .extracting(
                            Turf::getName
                    )
                    .containsExactlyInAnyOrder(
                            "Owner Test Arena",
                            "Chennai Cricket Ground"
                    );
        }

        @Test
        @DisplayName(
                "should return empty list "
                        + "when location does not exist"
        )
        void shouldReturnEmptyForUnknownLocation() {

            // Arrange

            turfRepository.save(
                    turf
            );

            // Act

            List<Turf> results =
                    turfRepository
                            .findByLocationIgnoreCase(
                                    "Mumbai"
                            );

            // Assert

            assertThat(
                    results
            ).isEmpty();
        }
    }

    @Nested
    @DisplayName("Delete Turf")
    class DeleteTurfTests {

        @Test
        @DisplayName(
                "should delete Turf successfully"
        )
        void shouldDeleteTurf() {

            // Arrange

            Turf savedTurf =
                    turfRepository.save(
                            turf
                    );

            Long turfId =
                    savedTurf.getId();

            // Act

            turfRepository.delete(
                    savedTurf
            );

            turfRepository.flush();

            // Assert

            Optional<Turf> result =
                    turfRepository.findById(
                            turfId
                    );

            assertThat(
                    result
            ).isEmpty();
        }
    }
}
