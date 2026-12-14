"""Tests for Step 3: Python Tree-sitter parser and symbol extraction."""

from __future__ import annotations

from app.models.parsing import RelationshipType, ResolutionStatus, SymbolType
from app.models.repository import Language
from app.parsing import parse_file

SAMPLE_PYTHON = '''"""Booking service module."""

from dataclasses import dataclass
from typing import Optional
import logging as log
from .models import Booking

@dataclass
class BookingService(BaseService):
    """Handles booking lifecycle."""

    default_currency: str = "USD"

    def __init__(self, repo) -> None:
        self.repo = repo

    @staticmethod
    def validate_id(booking_id: str) -> bool:
        return len(booking_id) > 0

    async def create_booking(self, user_id: str, amount: float = 0.0) -> Optional[Booking]:
        """Create a new booking."""
        if self.validate_id(user_id):
            return self.repo.save(user_id, amount)
        return None


class AuditService:
    def create_booking(self, event: str) -> None:
        log.info(event)
'''


def test_python_parser_extracts_symbols_imports_and_relationships() -> None:
    result = parse_file("src/booking/service.py", Language.PYTHON, SAMPLE_PYTHON)

    assert result.has_syntax_errors is False
    assert result.language == Language.PYTHON

    by_qual = {s.qualified_name: s for s in result.symbols}
    assert "src.booking.service" in by_qual
    assert by_qual["src.booking.service"].symbol_type == SymbolType.MODULE
    assert by_qual["src.booking.service"].docstring == "Booking service module."

    cls = by_qual["src.booking.service.BookingService"]
    assert cls.symbol_type == SymbolType.CLASS
    assert cls.decorators == ["@dataclass"]
    assert cls.docstring == "Handles booking lifecycle."
    assert "BaseService" in cls.signature

    validate_fn = by_qual["src.booking.service.BookingService.validate_id"]
    assert validate_fn.symbol_type == SymbolType.METHOD
    assert validate_fn.decorators == ["@staticmethod"]
    assert validate_fn.return_type == "bool"
    assert validate_fn.parameters == ["booking_id: str"]

    async_fn = by_qual["src.booking.service.BookingService.create_booking"]
    assert async_fn.signature.startswith("async def create_booking(")
    assert async_fn.return_type == "Optional[Booking]"
    assert async_fn.docstring == "Create a new booking."

    # Fields from class body and self.<attr>
    assert "src.booking.service.BookingService.default_currency" in by_qual
    assert (
        by_qual["src.booking.service.BookingService.default_currency"].symbol_type
        == SymbolType.FIELD
    )
    assert "src.booking.service.BookingService.repo" in by_qual

    # Duplicate method names across distinct classes must have distinct IDs
    audit_create = by_qual["src.booking.service.AuditService.create_booking"]
    assert audit_create.id != async_fn.id

    # Imports
    imp_mods = {(i.module_name, tuple(i.imported_names), i.is_relative) for i in result.imports}
    assert ("dataclasses", ("dataclass",), False) in imp_mods
    assert ("logging", (), False) in imp_mods
    assert ("models", ("Booking",), True) in imp_mods

    # Syntactic relationships carry confidence and unresolved status
    inherits = [r for r in result.relationships if r.relationship_type == RelationshipType.INHERITS]
    assert len(inherits) == 1
    assert inherits[0].target_name == "BaseService"
    assert inherits[0].resolution_status == ResolutionStatus.UNRESOLVED

    calls = [r for r in result.relationships if r.relationship_type == RelationshipType.CALLS]
    call_targets = {c.target_name for c in calls}
    assert "self.validate_id" in call_targets
    assert "self.repo.save" in call_targets
    assert all(0.0 < c.confidence < 1.0 for c in calls)
    assert all(c.resolution_status == ResolutionStatus.UNRESOLVED for c in calls)


def test_python_parser_tolerates_syntax_errors() -> None:
    broken = """
def healthy_before(x: int) -> int:
    return x + 1

def broken_func(
    return 42

class HealthyAfter:
    def run(self) -> None:
        pass
"""
    result = parse_file("src/broken.py", Language.PYTHON, broken)
    assert result.has_syntax_errors is True
    assert len(result.parse_errors) >= 1

    names = {s.name for s in result.symbols}
    assert "healthy_before" in names
    assert "HealthyAfter" in names
    assert "run" in names
