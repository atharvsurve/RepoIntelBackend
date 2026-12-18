package com.turfmanagement.turf_service.controller;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.time.LocalDate;
import java.time.LocalTime;
import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

import com.turfmanagement.turf_service.dto.request.CreateSlotRequest;
import com.turfmanagement.turf_service.dto.request.CreateTurfRequest;
import com.turfmanagement.turf_service.dto.response.TurfResponse;
import com.turfmanagement.turf_service.entity.TurfSlot;
import com.turfmanagement.turf_service.enums.TurfStatus;
import com.turfmanagement.turf_service.service.TurfService;

@WebMvcTest(TurfController.class)
class TurfControllerWebTest {

    @Autowired
    private MockMvc mockMvc;

    @MockitoBean
    private TurfService turfService;

    private static final Long OWNER_ID = 10L;
    private static final Long TURF_ID = 2L;
    private static final String OWNER_ROLE = "ROLE_OWNER";
    private static final LocalDate SLOT_DATE = LocalDate.of(2026, 9, 15);

    @Nested
    @DisplayName("POST /api/turfs")
    class CreateTurfTests {

        @Test
        void shouldCreateTurf() throws Exception {
            when(turfService.createTurf(eq(OWNER_ID), eq(OWNER_ROLE), any(CreateTurfRequest.class)))
                    .thenReturn(createTurfResponse());

            mockMvc.perform(post("/api/turfs")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validTurfJson()))
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.id").value(2))
                    .andExpect(jsonPath("$.name").value("Owner Test Arena"))
                    .andExpect(jsonPath("$.ownerId").value(10))
                    .andExpect(jsonPath("$.status").value("ACTIVE"));

            verify(turfService).createTurf(eq(OWNER_ID), eq(OWNER_ROLE), any(CreateTurfRequest.class));
        }

        @Test
        void shouldRejectBlankName() throws Exception {
            mockMvc.perform(post("/api/turfs")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "name":"",
                                      "location":"Chennai",
                                      "sportType":"FOOTBALL",
                                      "pricePerHour":1800.0
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(turfService, never()).createTurf(any(), any(), any());
        }

        @Test
        void shouldRejectMissingPrice() throws Exception {
            mockMvc.perform(post("/api/turfs")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "name":"Owner Test Arena",
                                      "location":"Chennai",
                                      "sportType":"FOOTBALL"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(turfService, never()).createTurf(any(), any(), any());
        }

        @Test
        void shouldRejectNonPositivePrice() throws Exception {
            mockMvc.perform(post("/api/turfs")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "name":"Owner Test Arena",
                                      "location":"Chennai",
                                      "sportType":"FOOTBALL",
                                      "pricePerHour":0
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(turfService, never()).createTurf(any(), any(), any());
        }
    }

    @Nested
    @DisplayName("GET Turf APIs")
    class GetTurfTests {

        @Test
        void shouldGetAllTurfs() throws Exception {
            when(turfService.getAllTurfs()).thenReturn(List.of(createTurfResponse()));

            mockMvc.perform(get("/api/turfs"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$").isArray())
                    .andExpect(jsonPath("$.length()").value(1))
                    .andExpect(jsonPath("$[0].id").value(2));

            verify(turfService).getAllTurfs();
        }

        @Test
        void shouldGetTurfById() throws Exception {
            when(turfService.getTurf(TURF_ID)).thenReturn(createTurfResponse());

            mockMvc.perform(get("/api/turfs/2"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.id").value(2))
                    .andExpect(jsonPath("$.ownerId").value(10));

            verify(turfService).getTurf(TURF_ID);
        }

        @Test
        void shouldSearchByLocation() throws Exception {
            when(turfService.searchByLocation("Chennai")).thenReturn(List.of(createTurfResponse()));

            mockMvc.perform(get("/api/turfs/search").param("location", "Chennai"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$[0].location").value("Chennai"));

            verify(turfService).searchByLocation("Chennai");
        }
    }

    @Nested
    @DisplayName("PUT and DELETE Turf APIs")
    class ModificationTests {

        @Test
        void shouldUpdateTurf() throws Exception {
            TurfResponse response = createTurfResponse();
            response.setName("Updated Arena");
            response.setPricePerHour(2000.0);

            when(turfService.updateTurf(eq(TURF_ID), eq(OWNER_ID), eq(OWNER_ROLE), any(CreateTurfRequest.class)))
                    .thenReturn(response);

            mockMvc.perform(put("/api/turfs/2")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "name":"Updated Arena",
                                      "location":"Chennai",
                                      "sportType":"FOOTBALL",
                                      "pricePerHour":2000.0
                                    }
                                    """))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.name").value("Updated Arena"))
                    .andExpect(jsonPath("$.ownerId").value(10));

            verify(turfService).updateTurf(eq(TURF_ID), eq(OWNER_ID), eq(OWNER_ROLE), any(CreateTurfRequest.class));
        }

        @Test
        void shouldDeleteTurf() throws Exception {
            mockMvc.perform(delete("/api/turfs/2")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE))
                    .andExpect(status().isOk())
                    .andExpect(content().string("Turf Deleted Successfully"));

            verify(turfService).deleteTurf(TURF_ID, OWNER_ID, OWNER_ROLE);
        }
    }

    @Nested
    @DisplayName("Slot APIs")
    class SlotTests {

        @Test
        void shouldCreateSlot() throws Exception {
            when(turfService.createSlot(eq(TURF_ID), eq(OWNER_ID), eq(OWNER_ROLE), any(CreateSlotRequest.class)))
                    .thenReturn(createSlot());

            mockMvc.perform(post("/api/turfs/2/slots")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content(validSlotJson()))
                    .andExpect(status().isCreated())
                    .andExpect(jsonPath("$.turfId").value(2))
                    .andExpect(jsonPath("$.slotNumber").value(10));

            verify(turfService).createSlot(eq(TURF_ID), eq(OWNER_ID), eq(OWNER_ROLE), any(CreateSlotRequest.class));
        }

        @Test
        void shouldRejectMissingSlotDate() throws Exception {
            mockMvc.perform(post("/api/turfs/2/slots")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .contentType(MediaType.APPLICATION_JSON)
                            .content("""
                                    {
                                      "slotNumber":10,
                                      "startTime":"09:00:00",
                                      "endTime":"10:00:00"
                                    }
                                    """))
                    .andExpect(status().isBadRequest());

            verify(turfService, never()).createSlot(any(), any(), any(), any());
        }

        @Test
        void shouldGenerateSlots() throws Exception {
            when(turfService.generateSlotsForDate(TURF_ID, OWNER_ID, OWNER_ROLE, SLOT_DATE))
                    .thenReturn(List.of(createSlot()));

            mockMvc.perform(post("/api/turfs/2/slots/generate")
                            .header("X-Customer-Id", OWNER_ID)
                            .header("X-User-Roles", OWNER_ROLE)
                            .param("date", "2026-09-15"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$").isArray())
                    .andExpect(jsonPath("$[0].slotNumber").value(10));

            verify(turfService).generateSlotsForDate(TURF_ID, OWNER_ID, OWNER_ROLE, SLOT_DATE);
        }

        @Test
        void shouldGetAvailableSlots() throws Exception {
            when(turfService.getAvailableSlots(TURF_ID, SLOT_DATE)).thenReturn(List.of(createSlot()));

            mockMvc.perform(get("/api/turfs/2/slots").param("date", "2026-09-15"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$[0].slotNumber").value(10));

            verify(turfService).getAvailableSlots(TURF_ID, SLOT_DATE);
        }

        @Test
        void shouldGetSlotByNumber() throws Exception {
            when(turfService.getSlotByNumber(TURF_ID, SLOT_DATE, 10)).thenReturn(createSlot());

            mockMvc.perform(get("/api/turfs/2/slots/number/10")
                            .param("date", "2026-09-15"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.slotNumber").value(10))
                    .andExpect(jsonPath("$.startTime").value("09:00:00"));

            verify(turfService).getSlotByNumber(TURF_ID, SLOT_DATE, 10);
        }

        @Test
        void shouldGetSlotById() throws Exception {
            when(turfService.getSlot(100L)).thenReturn(createSlot());

            mockMvc.perform(get("/api/turfs/slots/100"))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.turfId").value(2))
                    .andExpect(jsonPath("$.slotNumber").value(10));

            verify(turfService).getSlot(100L);
        }
    }

    private TurfResponse createTurfResponse() {
        TurfResponse response = new TurfResponse();
        response.setId(TURF_ID);
        response.setName("Owner Test Arena");
        response.setLocation("Chennai");
        response.setSportType("FOOTBALL");
        response.setPricePerHour(1800.0);
        response.setOwnerId(OWNER_ID);
        response.setStatus(TurfStatus.ACTIVE);
        return response;
    }

    private TurfSlot createSlot() {
        TurfSlot slot = new TurfSlot();
        slot.setTurfId(TURF_ID);
        slot.setSlotDate(SLOT_DATE);
        slot.setSlotNumber(10);
        slot.setStartTime(LocalTime.of(9, 0));
        slot.setEndTime(LocalTime.of(10, 0));
        slot.setAvailable(true);
        return slot;
    }

    private String validTurfJson() {
        return """
                {
                  "name":"Owner Test Arena",
                  "location":"Chennai",
                  "sportType":"FOOTBALL",
                  "pricePerHour":1800.0
                }
                """;
    }

    private String validSlotJson() {
        return """
                {
                  "slotDate":"2026-09-15",
                  "slotNumber":10,
                  "startTime":"09:00:00",
                  "endTime":"10:00:00"
                }
                """;
    }
}
