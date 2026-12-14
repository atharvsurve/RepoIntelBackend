"""Validation helpers for booking requests."""

from __future__ import annotations


def validate_seat_count(seats: int, max_seats: int = 8) -> bool:
    """Ensure requested seat count is within allowed bounds."""
    return 1 <= seats <= max_seats


def validate_user_token(user_id: str) -> bool:
    """Validate that a user identifier is non-empty and well-formed."""
    return bool(user_id and user_id.startswith("usr_"))
