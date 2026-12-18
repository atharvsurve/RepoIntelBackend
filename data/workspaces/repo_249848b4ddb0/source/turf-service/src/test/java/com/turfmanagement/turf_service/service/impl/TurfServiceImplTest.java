package com.turfmanagement.turf_service.service.impl;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.Optional;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.turfmanagement.turf_service.dto.response.TurfResponse;
import com.turfmanagement.turf_service.entity.Turf;
import com.turfmanagement.turf_service.enums.TurfStatus;
import com.turfmanagement.turf_service.exception.TurfAccessDeniedException;
import com.turfmanagement.turf_service.exception.TurfNotFoundException;
import com.turfmanagement.turf_service.repository.TurfRepository;
import com.turfmanagement.turf_service.repository.TurfSlotRepository;

@ExtendWith(MockitoExtension.class)
class TurfServiceImplTest {

    @Mock
    private TurfRepository turfRepository;

    @Mock
    private TurfSlotRepository turfSlotRepository;

    private TurfServiceImpl turfService;

    private Turf ownedTurf;

    @BeforeEach
    void setUp() {

        turfService =
                new TurfServiceImpl(
                        turfRepository,
                        turfSlotRepository
                );

        ownedTurf =
                new Turf();

        ownedTurf.setId(2L);
        ownedTurf.setOwnerId(10L);
        ownedTurf.setName("Owner Test Arena");
        ownedTurf.setLocation("Chennai");
        ownedTurf.setPricePerHour(1800.0);
        ownedTurf.setStatus(TurfStatus.ACTIVE);
    }

    @Nested
    @DisplayName("Get Turf")
    class GetTurfTests {

        @Test
        @DisplayName(
                "should return Turf when Turf ID exists"
        )
        void shouldReturnTurfWhenTurfExists() {

            when(
                    turfRepository.findById(2L)
            ).thenReturn(
                    Optional.of(ownedTurf)
            );

            TurfResponse response =
                    turfService.getTurf(2L);

            assertThat(response)
                    .isNotNull();

            assertThat(
                    response.getId()
            ).isEqualTo(2L);

            assertThat(
                    response.getOwnerId()
            ).isEqualTo(10L);

            assertThat(
                    response.getName()
            ).isEqualTo("Owner Test Arena");

            verify(
                    turfRepository
            ).findById(2L);
        }

        @Test
        @DisplayName(
                "should throw TurfNotFoundException "
                        + "when Turf does not exist"
        )
        void shouldThrowWhenTurfDoesNotExist() {

            when(
                    turfRepository.findById(999L)
            ).thenReturn(
                    Optional.empty()
            );

            assertThatThrownBy(
                    () -> turfService.getTurf(999L)
            )
                    .isInstanceOf(
                            TurfNotFoundException.class
                    )
                    .hasMessage(
                            "Turf not found with id: 999"
                    );

            verify(
                    turfRepository
            ).findById(999L);
        }
    }

    @Nested
    @DisplayName("Delete Turf")
    class DeleteTurfTests {

        @Test
        @DisplayName(
                "should allow owner to delete owned Turf"
        )
        void shouldAllowOwnerToDeleteOwnedTurf() {

            when(
                    turfRepository.findById(2L)
            ).thenReturn(
                    Optional.of(ownedTurf)
            );

            turfService.deleteTurf(
                    2L,
                    10L,
                    "ROLE_OWNER"
            );

            verify(
                    turfRepository
            ).delete(ownedTurf);
        }

        @Test
        @DisplayName(
                "should reject owner deleting "
                        + "another owner's Turf"
        )
        void shouldRejectDifferentOwner() {

            when(
                    turfRepository.findById(2L)
            ).thenReturn(
                    Optional.of(ownedTurf)
            );

            assertThatThrownBy(
                    () ->
                            turfService.deleteTurf(
                                    2L,
                                    99L,
                                    "ROLE_OWNER"
                            )
            )
                    .isInstanceOf(
                            TurfAccessDeniedException.class
                    )
                    .hasMessage(
                            "You cannot manage another owner's Turf"
                    );

            verify(
                    turfRepository,
                    never()
            ).delete(ownedTurf);
        }

        @Test
        @DisplayName(
                "should allow ADMIN to delete any Turf"
        )
        void shouldAllowAdminToDeleteAnyTurf() {

            when(
                    turfRepository.findById(2L)
            ).thenReturn(
                    Optional.of(ownedTurf)
            );

            turfService.deleteTurf(
                    2L,
                    999L,
                    "ROLE_ADMIN"
            );

            verify(
                    turfRepository
            ).delete(ownedTurf);
        }

        @Test
        @DisplayName(
                "should reject CUSTOMER managing a Turf"
        )
        void shouldRejectCustomer() {

            when(
                    turfRepository.findById(2L)
            ).thenReturn(
                    Optional.of(ownedTurf)
            );

            assertThatThrownBy(
                    () ->
                            turfService.deleteTurf(
                                    2L,
                                    10L,
                                    "ROLE_CUSTOMER"
                            )
            )
                    .isInstanceOf(
                            TurfAccessDeniedException.class
                    )
                    .hasMessage(
                            "Only an owner or administrator "
                                    + "can manage a Turf"
                    );

            verify(
                    turfRepository,
                    never()
            ).delete(ownedTurf);
        }
    }
}