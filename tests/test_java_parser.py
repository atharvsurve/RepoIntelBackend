"""Tests for Step 8: Java Tree-sitter parser, overloads, interfaces, and syntax errors."""

from __future__ import annotations

from app.models.parsing import RelationshipType, ResolutionStatus, SymbolType
from app.models.repository import Language
from app.parsing import parse_file

SAMPLE_JAVA = """package com.booking;

import java.util.List;
import com.booking.policy.*;

/**
 * Policy interface for reservation refunds.
 */
public interface RefundPolicy {
    int computeRefundCents(int amountCents, int hoursBefore);
}

@Service
public class BookingController extends BaseController implements RefundPolicy {
    private final RefundService refundService;

    public BookingController(RefundService refundService) {
        this.refundService = refundService;
    }

    @Override
    public int computeRefundCents(int amountCents, int hoursBefore) {
        return refundService.calculate(amountCents, hoursBefore);
    }

    public int computeRefundCents(int amountCents) {
        return computeRefundCents(amountCents, 24);
    }
}
"""


def test_java_parser_extracts_classes_interfaces_overloads_and_rels() -> None:
    result = parse_file("java/BookingController.java", Language.JAVA, SAMPLE_JAVA)
    assert result.has_syntax_errors is False
    assert result.language == Language.JAVA

    by_sig = {s.signature: s for s in result.symbols}
    iface = next(s for s in result.symbols if s.name == "RefundPolicy")
    assert iface.symbol_type == SymbolType.INTERFACE
    assert iface.qualified_name == "com.booking.RefundPolicy"
    assert iface.docstring is not None and "Policy interface" in iface.docstring

    cls = next(
        s
        for s in result.symbols
        if s.name == "BookingController" and s.symbol_type == SymbolType.CLASS
    )
    assert cls.decorators == ["@Service"]

    ctor = next(s for s in result.symbols if s.symbol_type == SymbolType.CONSTRUCTOR)
    assert ctor.qualified_name == "com.booking.BookingController.BookingController"

    field = next(s for s in result.symbols if s.symbol_type == SymbolType.FIELD)
    assert field.name == "refundService"
    assert field.return_type == "RefundService"

    # Overloaded methods share qualified_name but MUST have distinct signature & stable IDs
    overloads = [
        s
        for s in result.symbols
        if s.symbol_type == SymbolType.METHOD
        and s.qualified_name == "com.booking.BookingController.computeRefundCents"
    ]
    assert len(overloads) == 2
    assert overloads[0].id != overloads[1].id
    assert overloads[0].signature != overloads[1].signature
    assert "int computeRefundCents(int amountCents)" in by_sig

    # Inheritance / implements / syntactic calls
    rel_types = {(r.relationship_type, r.target_name) for r in result.relationships}
    assert (RelationshipType.INHERITS, "BaseController") in rel_types
    assert (RelationshipType.IMPLEMENTS, "RefundPolicy") in rel_types
    assert (RelationshipType.CALLS, "refundService.calculate") in rel_types
    assert all(r.resolution_status == ResolutionStatus.UNRESOLVED for r in result.relationships)

    # Imports
    imp_mods = {(i.module_name, tuple(i.imported_names)) for i in result.imports}
    assert ("java.util", ("List",)) in imp_mods
    assert ("com.booking.policy", ("*",)) in imp_mods


def test_java_parser_tolerates_syntax_errors() -> None:
    broken_java = """package com.demo;
public class Broken {
    public void okBefore() { int a = 1; }
    public void broken( {
    public int okAfter() { return 2; }
}
"""
    result = parse_file("src/Broken.java", Language.JAVA, broken_java)
    assert result.has_syntax_errors is True
    names = {s.name for s in result.symbols}
    assert "Broken" in names
    assert "okBefore" in names
