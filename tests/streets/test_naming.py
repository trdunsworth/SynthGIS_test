"""
Tests for street name generation in synthgis.streets.naming.

Covers StreetNameParts assembly, StreetNameGenerator patterns,
unique name generation, hierarchical name sets, and parsing.
"""

from __future__ import annotations

import numpy as np
import pytest

from synthgis.streets.naming import (
    STREET_NAMES,
    STREET_POST_TYPES,
    STREET_PRE_DIRECTIONALS,
    StreetNameGenerator,
    StreetNameParts,
    parse_street_name,
)


# ─── StreetNameParts tests ──────────────────────────────────────────────────

def test_street_name_parts_defaults():
    parts = StreetNameParts(name="Main")
    assert parts.name == "Main"
    assert parts.pre_modifier is None
    assert parts.pre_directional is None
    assert parts.full_name() == "Main"


def test_street_name_parts_full_name():
    parts = StreetNameParts(
        pre_modifier="Old",
        pre_directional="N",
        pre_type="Old",
        pre_type_separator="of the",
        name="Main",
        post_type="St",
        post_directional="N",
        post_modifier="Ext",
    )
    full = parts.full_name()
    assert "Old" in full
    assert "N" in full
    assert "Main" in full
    assert "St" in full


def test_street_name_parts_to_dict():
    parts = StreetNameParts(pre_directional="N", name="Main", post_type="St")
    d = parts.to_dict()
    assert d["St_PreDir"] == "N"
    assert d["St_Name"] == "Main"
    assert d["St_PosTyp"] == "St"


# ─── StreetNameGenerator.generate tests ─────────────────────────────────────

def test_generate_returns_dict():
    rng = np.random.default_rng(42)
    result = StreetNameGenerator.generate(rng)
    assert isinstance(result, dict)
    assert "St_Name" in result
    assert result["St_Name"] in STREET_NAMES


def test_generate_deterministic():
    rng1 = np.random.default_rng(42)
    rng2 = np.random.default_rng(42)
    r1 = StreetNameGenerator.generate(rng1)
    r2 = StreetNameGenerator.generate(rng2)
    assert r1 == r2


def test_generate_has_post_type():
    rng = np.random.default_rng(42)
    for _ in range(20):
        result = StreetNameGenerator.generate(rng)
        assert result["St_PosTyp"] in STREET_POST_TYPES


# ─── StreetNameGenerator.generate_unique tests ──────────────────────────────

def test_generate_unique_names():
    rng = np.random.default_rng(42)
    gen = StreetNameGenerator(rng)
    names = gen.generate_unique(5)
    full_names = [gen._dict_to_full(n) for n in names]
    assert len(full_names) == 5
    assert len(set(full_names)) == 5  # All unique


def test_generate_unique_respects_max_attempts():
    rng = np.random.default_rng(42)
    gen = StreetNameGenerator(rng)
    # Should not hang even if uniqueness is hard
    names = gen.generate_unique(100)
    assert len(names) <= 100


# ─── StreetNameGenerator.generate_hierarchical_set tests ────────────────────

def test_generate_hierarchical_set():
    rng = np.random.default_rng(42)
    gen = StreetNameGenerator(rng)
    result = gen.generate_hierarchical_set(3, 5, 10)
    assert "arterial" in result
    assert "collector" in result
    assert "local" in result
    assert len(result["arterial"]) == 3
    assert len(result["collector"]) == 5
    assert len(result["local"]) == 10


def test_hierarchical_arterial_types():
    """Arterials should use formal road types."""
    rng = np.random.default_rng(42)
    gen = StreetNameGenerator(rng)
    result = gen.generate_hierarchical_set(5, 0, 0)
    arterial_types = {"Blvd", "Ave", "Pkwy", "Hwy", "Tpke"}
    for name_dict in result["arterial"]:
        assert name_dict["St_PosTyp"] in arterial_types


# ─── parse_street_name tests ────────────────────────────────────────────────

def test_parse_street_name_simple():
    parts = parse_street_name("Main St")
    assert parts.post_type == "St"
    assert parts.name == "Main"


def test_parse_street_name_with_direction():
    parts = parse_street_name("N Main St")
    assert parts.pre_directional == "N"
    assert parts.post_type == "St"


def test_parse_street_name_unknown():
    parts = parse_street_name("Something Else")
    assert parts.name == "Something Else"
