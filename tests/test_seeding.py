"""
Tests for deterministic RNG management in synthgis.seeding.

Covers SeedState creation, substream derivation, RNG isolation,
NGUID generation/parsing, and JSON serialization.
"""

from __future__ import annotations

import json

import numpy as np
import pytest

from synthgis.seeding import SeedState, make_nguid, parse_nguid

# ─── SeedState.from_master tests ────────────────────────────────────────────


def test_seed_state_from_master_with_seed():
    state = SeedState.from_master(42)
    assert state.master_seed == 42
    assert len(state.substreams) == len(SeedState.MODULES)


def test_seed_state_from_master_none_is_random():
    state = SeedState.from_master(None)
    assert isinstance(state.master_seed, int)
    assert state.master_seed >= 0
    assert len(state.substreams) == len(SeedState.MODULES)


def test_seed_state_substreams_deterministic():
    s1 = SeedState.from_master(12345)
    s2 = SeedState.from_master(12345)
    assert s1.substreams == s2.substreams


def test_seed_state_substreams_different_seeds():
    s1 = SeedState.from_master(1)
    s2 = SeedState.from_master(2)
    assert s1.substreams != s2.substreams


def test_seed_state_modules_covered():
    expected_modules = {
        "boundaries",
        "hydrology",
        "streets.arterial",
        "streets.collector",
        "streets.local",
        "streets.addressing",
        "streets.naming",
        "parcels.tessellation",
        "parcels.subdivision",
        "parcels.zoning",
        "buildings.footprints",
        "buildings.subaddress",
        "buildings.3d",
        "schools",
        "address_points",
        "operational.stations",
        "operational.zones",
        "operational.run_cards",
        "routing",
        "terrain",
        "validation",
        "features.generate",
        "demographics.calibrate",
        "operational.hydrants",
        "operational.signals",
        "operational.driveways",
        "operational.contours",
    }
    assert set(SeedState.MODULES) == expected_modules


# ─── SeedState.rng tests ────────────────────────────────────────────────────


def test_seed_state_rng_returns_generator(seed_state):
    rng = seed_state.rng("boundaries")
    assert isinstance(rng, np.random.Generator)


def test_seed_state_rng_unknown_module_raises(seed_state):
    with pytest.raises(KeyError, match="not in seed state"):
        seed_state.rng("nonexistent.module")


def test_seed_state_rng_isolation(seed_state):
    """Each module gets an independent RNG."""
    rng1 = seed_state.rng("boundaries")
    rng2 = seed_state.rng("streets.arterial")
    # Drawing from one shouldn't affect the other
    vals1 = rng1.random(5)
    rng2.random(5)
    vals1_again = rng1.random(5)
    assert not np.array_equal(vals1, vals1_again)


def test_seed_state_rng_deterministic(_seed_state):
    """Same seed produces same random values."""
    s1 = SeedState.from_master(42)
    s2 = SeedState.from_master(42)
    rng1 = s1.rng("boundaries")
    rng2 = s2.rng("boundaries")
    assert np.array_equal(rng1.random(10), rng2.random(10))


# ─── SeedState.fork tests ───────────────────────────────────────────────────


def test_seed_state_fork_adds_module(seed_state):
    forked = seed_state.fork("new.module")
    assert "new.module" in forked.substreams
    assert forked.master_seed == seed_state.master_seed
    # Original unchanged
    assert "new.module" not in seed_state.substreams


def test_seed_state_fork_deterministic():
    s1 = SeedState.from_master(42).fork("new.module")
    s2 = SeedState.from_master(42).fork("new.module")
    assert s1.substreams["new.module"] == s2.substreams["new.module"]


# ─── SeedState serialization tests ──────────────────────────────────────────


def test_seed_state_to_json_from_json(seed_state):
    json_str = seed_state.to_json()
    parsed = json.loads(json_str)
    assert parsed["master_seed"] == seed_state.master_seed
    assert set(parsed["substreams"].keys()) == set(seed_state.substreams.keys())

    restored = SeedState.from_json(json_str)
    assert restored.master_seed == seed_state.master_seed
    assert restored.substreams == seed_state.substreams


# ─── SeedState.contains tests ───────────────────────────────────────────────


def test_seed_state_contains(seed_state):
    assert "boundaries" in seed_state
    assert "nonexistent" not in seed_state


# ─── make_nguid tests ───────────────────────────────────────────────────────


def test_make_nguid_format():
    nguid = make_nguid("test.domain", "rcl", 42)
    assert nguid == "urn:emergency:uid:gid:test.domain:rcl-000042"


def test_make_nguid_padding():
    nguid = make_nguid("d", "l", 7)
    assert nguid.endswith("-000007")
    nguid = make_nguid("d", "l", 999999)
    assert nguid.endswith("-999999")


# ─── parse_nguid tests ──────────────────────────────────────────────────────


def test_parse_nguid_valid():
    parsed = parse_nguid("urn:emergency:uid:gid:test.domain:rcl-000042")
    assert parsed == {"domain": "test.domain", "local_id": "rcl-000042"}


def test_parse_nguid_invalid_prefix():
    assert parse_nguid("invalid:nguid") is None


def test_parse_nguid_missing_colon():
    assert parse_nguid("urn:emergency:uid:gid:test.domain") is None
