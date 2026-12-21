"""
Tests for geocoding module (synthgis.geocoding).

Tests address validation with mocked geocoder responses to avoid
network calls.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from synthgis.geocoding import GeocodeResult, SynthAddressValidator, create_address_validator

# ─── GeocodeResult tests ────────────────────────────────────────────────────


def test_geocode_result_creation():
    result = GeocodeResult(
        address="123 Main St",
        latitude=40.7128,
        longitude=-74.0060,
        provider="nominatim",
        raw={"raw": "data"},
    )
    assert result.address == "123 Main St"
    assert result.latitude == 40.7128
    assert result.longitude == -74.0060
    assert result.provider == "nominatim"
    assert result.raw == {"raw": "data"}


# ─── SynthAddressValidator tests ────────────────────────────────────────────


def test_validator_init_nominatim():
    validator = SynthAddressValidator(provider="nominatim")
    assert validator.provider_name == "nominatim"
    assert validator.timeout == 10
    assert validator.geocoder is not None


def test_validator_init_photon():
    validator = SynthAddressValidator(provider="photon", timeout=30)
    assert validator.provider_name == "photon"
    assert validator.timeout == 30


def test_validator_init_invalid_provider():
    with pytest.raises(ValueError, match="Unknown geocoding provider"):
        SynthAddressValidator(provider="invalid")


def test_validator_geocode_success():
    validator = SynthAddressValidator(provider="nominatim")
    mock_location = MagicMock()
    mock_location.latitude = 40.7128
    mock_location.longitude = -74.0060
    mock_location.raw = {"raw": "data"}
    with patch.object(validator.geocoder, "geocode", return_value=mock_location):
        result = validator.geocode("123 Main St, New York, NY")
    assert result is not None
    assert result.address == "123 Main St, New York, NY"
    assert result.latitude == 40.7128
    assert result.longitude == -74.0060


def test_validator_geocode_not_found():
    validator = SynthAddressValidator(provider="nominatim")
    with patch.object(validator.geocoder, "geocode", return_value=None):
        result = validator.geocode("Nonexistent Address, Nowhere")
    assert result is None


def test_validator_geocode_timeout():
    from geopy.exc import GeocoderTimedOut

    validator = SynthAddressValidator(provider="nominatim")
    with patch.object(validator.geocoder, "geocode", side_effect=GeocoderTimedOut("timeout")):
        result = validator.geocode("123 Main St")
    assert result is None


def test_validator_reverse_geocode_success():
    validator = SynthAddressValidator(provider="nominatim")
    mock_location = MagicMock()
    mock_location.address = "123 Main St, New York, NY"
    mock_location.latitude = 40.7128
    mock_location.longitude = -74.0060
    mock_location.raw = {"raw": "data"}
    with patch.object(validator.geocoder, "reverse", return_value=mock_location):
        result = validator.reverse_geocode(40.7128, -74.0060)
    assert result is not None
    assert result.address == "123 Main St, New York, NY"


def test_validator_reverse_geocode_timeout():
    from geopy.exc import GeocoderTimedOut

    validator = SynthAddressValidator(provider="nominatim")
    with patch.object(validator.geocoder, "reverse", side_effect=GeocoderTimedOut("timeout")):
        result = validator.reverse_geocode(40.7128, -74.0060)
    assert result is None


def test_validator_validate_synthetic_address_found():
    validator = SynthAddressValidator(provider="nominatim")
    mock_location = MagicMock()
    mock_location.latitude = 40.7128
    mock_location.longitude = -74.0060
    mock_location.raw = {}
    mock_location.address = "Main St, New York, NY"
    with patch.object(validator.geocoder, "geocode", return_value=mock_location):
        result = validator.validate_synthetic_address("Main St", "New York", "NY")
    assert result["address"] == "Main St, New York, NY"
    assert result["geocodable"] is True
    assert result["provider"] == "nominatim"


def test_validator_validate_synthetic_address_not_found():
    validator = SynthAddressValidator(provider="nominatim")
    with patch.object(validator.geocoder, "geocode", return_value=None):
        result = validator.validate_synthetic_address("Nonexistent St", "Nowhere", "ZZ")
    assert result["geocodable"] is False
    assert result["latitude"] is None


# ─── Factory function tests ─────────────────────────────────────────────────


def test_create_address_validator():
    validator = create_address_validator(provider="photon", timeout=60)
    assert isinstance(validator, SynthAddressValidator)
    assert validator.provider_name == "photon"
    assert validator.timeout == 60
