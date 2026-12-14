"""Core domain models for reservations and refunds."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class BookingStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"


@dataclass
class Booking:
    booking_id: str
    user_id: str
    amount_cents: int
    status: BookingStatus = BookingStatus.PENDING
    refundable: bool = True
