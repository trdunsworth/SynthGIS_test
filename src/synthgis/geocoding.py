"""
Geocoding integration for SynthGIS.

Provides address validation against real geocoders (Nominatim, Photon)
and reverse-geocoding for QA of synthetic addresses.

Integrates the geopy library for geocoding services.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from geopy.geocoders import Nominatim, Photon
from geopy.location import Location
from geopy.exc import GeocoderTimedOut, GeocoderServiceError


@dataclass
class GeocodeResult:
    """Result of a geocoding query."""
    address: str
    latitude: float
    longitude: float
    provider: str
    raw: dict


class SynthAddressValidator:
    """
    Validates synthetic addresses against real geocoders.

    Can be used to check that synthetic addresses follow plausible
    patterns and to perform QA on generated address data.
    """

    def __init__(self, provider: str = "nominatim", timeout: int = 10):
        """
        Initialize the geocoder.

        Args:
            provider: Geocoding provider ("nominatim" or "photon").
            timeout: Request timeout in seconds.
        """
        self.provider_name = provider
        self.timeout = timeout
        if provider == "nominatim":
            self.geocoder = Nominatim(user_agent="synthgis-validator", timeout=timeout)
        elif provider == "photon":
            self.geocoder = Photon(timeout=timeout)
        else:
            raise ValueError(f"Unknown geocoding provider: {provider}")

    def geocode(self, address: str) -> Optional[GeocodeResult]:
        """
        Geocode an address string to coordinates.

        Args:
            address: Address string to geocode.

        Returns:
            GeocodeResult or None if geocoding failed.
        """
        try:
            location = self.geocoder.geocode(address, timeout=self.timeout)
            if location is None:
                return None
            return GeocodeResult(
                address=address,
                latitude=location.latitude,
                longitude=location.longitude,
                provider=self.provider_name,
                raw=location.raw,
            )
        except (GeocoderTimedOut, GeocoderServiceError):
            return None

    def reverse_geocode(self, latitude: float, longitude: float) -> Optional[GeocodeResult]:
        """
        Reverse-geocode coordinates to an address.

        Args:
            latitude: Latitude in decimal degrees.
            longitude: Longitude in decimal degrees.

        Returns:
            GeocodeResult or None if reverse geocoding failed.
        """
        try:
            location = self.geocoder.reverse((latitude, longitude), timeout=self.timeout)
            if location is None:
                return None
            return GeocodeResult(
                address=location.address,
                latitude=location.latitude,
                longitude=location.longitude,
                provider=self.provider_name,
                raw=location.raw,
            )
        except (GeocoderTimedOut, GeocoderServiceError):
            return None

    def validate_synthetic_address(
        self,
        street_name: str,
        city: str,
        state: str,
        postal_code: Optional[str] = None,
    ) -> dict:
        """
        Validate that a synthetic address pattern is plausible.

        Attempts to geocode the address and returns validation info.

        Args:
            street_name: Street name (e.g., "Main St").
            city: City name.
            state: State code.
            postal_code: Optional ZIP/postal code.

        Returns:
            Dictionary with validation results.
        """
        address_parts = [street_name, city, state]
        if postal_code:
            address_parts.append(postal_code)
        address = ", ".join(address_parts)

        result = self.geocode(address)

        return {
            "address": address,
            "geocodable": result is not None,
            "provider": self.provider_name,
            "latitude": result.latitude if result else None,
            "longitude": result.longitude if result else None,
            "matched_address": result.address if result else None,
        }


def create_address_validator(
    provider: str = "nominatim", timeout: int = 10
) -> SynthAddressValidator:
    """Factory function to create an address validator."""
    return SynthAddressValidator(provider=provider, timeout=timeout)
