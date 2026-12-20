"""
Address geocoding and validation for SynthGIS.

Validates synthetic addresses against real-world geocoding services
(Nominatim, Photon) for QA. Provides batch geocoding validation
and coordinate-to-address reverse lookups.

Integrates geopy for geocoding service access.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import geopandas as gpd
from geopy.geocoders import Nominatim, Photon
from geopy.extra.rate_limiter import RateLimiter
from shapely.geometry import Point


@dataclass(slots=True)
class GeocodeResult:
    """Result of geocoding a single address."""
    address: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    formatted_address: Optional[str] = None
    provider: Optional[str] = None
    confidence: Optional[float] = None
    error: Optional[str] = None


@dataclass(slots=True)
class ValidationResult:
    """Result of validating a batch of addresses."""
    total_addresses: int
    matched: int
    unmatched: int
    results: list[GeocodeResult] = field(default_factory=list)
    match_rate: float = 0.0
    avg_confidence: float = 0.0


class Geocoder:
    """
    Address geocoder using Nominatim and/or Photon services.

    Provides forward geocoding (address → coordinates) and reverse
    geocoding (coordinates → address) with rate limiting and
    fallback between providers.
    """

    def __init__(
        self,
        provider: str = "nominatim",
        user_agent: str = "synthgis",
        timeout: int = 10,
        min_delay_seconds: float = 1.0,
    ):
        """
        Initialize the geocoder.

        Args:
            provider: Geocoding service ("nominatim" or "photon").
            user_agent: User agent string for the geocoding service.
            timeout: Request timeout in seconds.
            min_delay_seconds: Minimum delay between requests (rate limiting).
        """
        self.provider = provider
        self.user_agent = user_agent
        self.timeout = timeout
        self.min_delay_seconds = min_delay_seconds

        if provider == "nominatim":
            self._geocoder = Nominatim(user_agent=user_agent, timeout=timeout)
        elif provider == "photon":
            self._geocoder = Photon(user_agent=user_agent, timeout=timeout)
        else:
            raise ValueError(f"Unknown provider: {provider}. Use 'nominatim' or 'photon'.")

        self._geocode = RateLimiter(
            self._geocoder.geocode,
            min_delay_seconds=min_delay_seconds,
        )
        self._reverse = RateLimiter(
            self._geocoder.reverse,
            min_delay_seconds=min_delay_seconds,
        )

    def geocode(self, address: str) -> GeocodeResult:
        """
        Geocode a single address to coordinates.

        Args:
            address: Address string to geocode.

        Returns:
            GeocodeResult with coordinates and metadata.
        """
        try:
            location = self._geocode(address)
            if location is None:
                return GeocodeResult(
                    address=address,
                    provider=self.provider,
                    error="No results found",
                )

            return GeocodeResult(
                address=address,
                latitude=location.latitude,
                longitude=location.longitude,
                formatted_address=location.address,
                provider=self.provider,
                confidence=location.raw.get("confidence"),
            )
        except Exception as exc:  # noqa: BLE001
            return GeocodeResult(
                address=address,
                provider=self.provider,
                error=str(exc),
            )

    def reverse(
        self,
        latitude: float,
        longitude: float,
    ) -> GeocodeResult:
        """
        Reverse geocode coordinates to an address.

        Args:
            latitude: Latitude in decimal degrees.
            longitude: Longitude in decimal degrees.

        Returns:
            GeocodeResult with formatted address.
        """
        try:
            location = self._reverse((latitude, longitude))
            if location is None:
                return GeocodeResult(
                    address=f"{latitude}, {longitude}",
                    provider=self.provider,
                    error="No results found",
                )

            return GeocodeResult(
                address=f"{latitude}, {longitude}",
                latitude=latitude,
                longitude=longitude,
                formatted_address=location.address,
                provider=self.provider,
                confidence=location.raw.get("confidence"),
            )
        except Exception as exc:  # noqa: BLE001
            return GeocodeResult(
                address=f"{latitude}, {longitude}",
                latitude=latitude,
                longitude=longitude,
                provider=self.provider,
                error=str(exc),
            )

    def geocode_batch(
        self,
        addresses: list[str],
    ) -> ValidationResult:
        """
        Geocode a batch of addresses.

        Args:
            addresses: List of address strings to geocode.

        Returns:
            ValidationResult with match rate and individual results.
        """
        results: list[GeocodeResult] = []
        matched = 0

        for address in addresses:
            result = self.geocode(address)
            results.append(result)
            if result.error is None and result.latitude is not None:
                matched += 1

        total = len(addresses)
        match_rate = matched / total if total > 0 else 0.0

        confidences = [
            r.confidence for r in results
            if r.confidence is not None
        ]
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        return ValidationResult(
            total_addresses=total,
            matched=matched,
            unmatched=total - matched,
            results=results,
            match_rate=match_rate,
            avg_confidence=avg_confidence,
        )

    def results_to_geodataframe(
        self,
        result: ValidationResult,
    ) -> gpd.GeoDataFrame:
        """
        Convert validation results to a GeoDataFrame.

        Args:
            result: ValidationResult from geocode_batch.

        Returns:
            GeoDataFrame with matched addresses as Point geometries
            and unmatched addresses as null geometries.
        """
        records = []
        for r in result.results:
            if r.latitude is not None and r.longitude is not None:
                geometry = Point(r.longitude, r.latitude)
            else:
                geometry = None

            records.append({
                "address": r.address,
                "formatted_address": r.formatted_address or "",
                "provider": r.provider or "",
                "confidence": r.confidence if r.confidence is not None else -1.0,
                "matched": r.error is None,
                "error": r.error or "",
                "geometry": geometry,
            })

        return gpd.GeoDataFrame(records, crs="EPSG:4326")


def create_geocoder(
    provider: str = "nominatim",
    user_agent: str = "synthgis",
    timeout: int = 10,
    min_delay_seconds: float = 1.0,
) -> Geocoder:
    """Factory function to create a Geocoder."""
    return Geocoder(
        provider=provider,
        user_agent=user_agent,
        timeout=timeout,
        min_delay_seconds=min_delay_seconds,
    )


def validate_addresses_against_nominatim(
    addresses: list[str],
    user_agent: str = "synthgis",
) -> ValidationResult:
    """
    Convenience function to validate addresses against Nominatim.

    Args:
        addresses: List of address strings.
        user_agent: User agent string.

    Returns:
        ValidationResult with geocoding results.
    """
    geocoder = Geocoder(provider="nominatim", user_agent=user_agent)
    return geocoder.geocode_batch(addresses)


def validate_addresses_against_photon(
    addresses: list[str],
    user_agent: str = "synthgis",
) -> ValidationResult:
    """
    Convenience function to validate addresses against Photon.

    Args:
        addresses: List of address strings.
        user_agent: User agent string.

    Returns:
        ValidationResult with geocoding results.
    """
    geocoder = Geocoder(provider="photon", user_agent=user_agent)
    return geocoder.geocode_batch(addresses)
