"""
Configuration models for SynthGIS using Pydantic.

All configuration is loaded from YAML and validated at startup.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_yaml import parse_yaml_file_as


class RoadClass(StrEnum):
    """NENA RoadClass domain values (Kansas 13-tier RDCLASS)."""

    INTERSTATE = "I"
    US_HIGHWAY = "US"
    STATE_HIGHWAY = "SH"
    COUNTY = "CO"
    LOCAL = "LO"
    PRIVATE = "PV"
    RAMP = "RA"
    TRAIL = "TR"
    ALLEY = "AL"
    SERVICE = "SV"
    WALKWAY = "WW"
    PARKING_LOT = "PL"
    VEHICULAR_TRAIL = "VT"
    OTHER = "OT"


class Parity(StrEnum):
    """NENA address parity domain values."""

    EVEN = "E"
    ODD = "O"
    BOTH = "B"
    ZERO = "Z"


class OneWay(StrEnum):
    """NENA OneWay domain values."""

    BOTH = "B"
    FROM_TO = "FT"
    TO_FROM = "TF"


class PlaceType(StrEnum):
    """NENA SiteStructureAddressPoint PlaceType."""

    SITE = "S"
    STRUCTURE = "ST"
    BUILDING = "B"
    UNIT = "U"


class Placement(StrEnum):
    """NENA SiteStructureAddressPoint Placement."""

    CENTROID = "CEN"
    ENTRANCE = "ENT"
    STRUCTURE = "STR"
    PARCEL = "PAR"


class Classification(StrEnum):
    """NENA road functional classification."""

    PRIMARY = "Primary"
    SECONDARY = "Secondary"
    TERTIARY = "Tertiary"
    UNIMPROVED = "Unimproved"


class SegmentType(StrEnum):
    """NENA street segment type."""

    OTHER_CENTERLINE = "OTHER CENTERLINE"
    BRIDGE_OVERPASS = "BRIDGE/OVERPASS"
    INTERSTATE = "INTERSTATE"
    DRIVEWAY = "DRIVEWAY"
    HOV = "HOV"


class SurfaceType(StrEnum):
    """Road surface type."""

    ASPHALT = "ASPHALT"
    GRAVEL = "GRAVEL"
    DIRT = "DIRT"
    SOIL = "SOIL"
    MINIMUM = "MINIMUM"
    PROPOSED = "PROPOSED"


class SiteClass(StrEnum):
    """NENA SITECLASS codes (700-series)."""

    RESIDENTIAL = "700"
    INDUSTRIAL = "710"
    COMMERCIAL = "720"
    EDUCATION = "730"
    PUBLIC_SAFETY = "740"
    UTILITY = "750"
    FINANCIAL = "760"
    POSTAL = "780"
    BUILDING_GENERAL = "790"
    MEDICAL = "800"
    AVIATION = "810"
    RECREATION = "820"
    GOVERNMENT = "830"
    OTHER = "840"
    WATER = "850"


class UnitType(StrEnum):
    """NENA unit/subaddress type."""

    APT = "APT"
    STE = "STE"
    LOT = "LOT"
    BLDG = "BLDG"
    UNIT = "UNIT"
    RM = "RM"
    SEAT = "SEAT"
    FLR = "FLR"


class AddressStatus(StrEnum):
    """Address point lifecycle status."""

    CURRENT = "Current"
    RETIRED = "Retired"


class PlaceName(StrEnum):
    """Municipality/place names for unincorporated communities."""

    SUPPLY = "Supply"
    CHAMPLAIN = "Champlain"
    HUSTLE = "Hustle"
    TAPPAHANNOCK = "Tappahannock"
    DUNNSVILLE = "Dunnsville"
    CENTER_CROSS = "Center Cross"
    LORETTO = "Loretto"
    CARET = "Caret"
    BOWLING_GREEN = "Bowling Green"
    SAINT_STEPHENS_CHURCH = "Saint Stephens Church"
    MILLERS_TAVERN = "Millers Tavern"
    BRUINGTON = "Bruington"
    LANEVIEW = "Laneview"
    OUTSIDE_COUNTY = "Outside County"


class EsnPsapMsagConfig(BaseModel):
    """Emergency service numbering configuration for 9-1-1."""

    esn_county_wide: str = Field(default="243", description="County-wide ESN")
    esn_list: list[str] = Field(
        default_factory=lambda: ["243", "244", "245"], description="All ESNs in county"
    )
    psap_count: int = Field(default=3, ge=1, le=10, description="Number of PSAPs")
    msag_communities: list[str] = Field(
        default_factory=lambda: ["Tappahannock", "Dunnsville", "Loretto", "Caret", "Bowling Green"],
        description="MSAG communities",
    )


class LandUseType(StrEnum):
    """NENA/ALX land use classification (LANDCODE/LANDDESC)."""

    # Residential (Alexandria: CONDO GARDEN 23%, DETACHED HOUSE 19%, etc.)
    CONDO_GARDEN = "701"  # Condominium (Garden)
    DETACHED_HOUSE = "702"  # Detached House
    CONDO_HI_RISE = "703"  # Condominium (High-Rise)
    ROW_TOWNHOUSE = "704"  # Row/Townhouse
    SEMI_DETACHED = "705"  # Semi-Detached
    CONDO_TOWNHOUSE = "706"  # Condominium (Townhouse)
    CONDO_MASTER_CARD = "707"  # Condominium Master Card
    VACANT_RESIDENTIAL = "708"  # Vacant Residential
    VACANT_COMMERCIAL = "709"  # Vacant Commercial
    # Commercial
    GENERAL_COMMERCIAL = "720"  # General Commercial
    OFFICE = "721"  # Office
    RETAIL_RESTAURANT = "722"  # Retail/Restaurant
    # Civic/Public
    PARKS_PLAYGROUNDS = "730"  # Parks/Playgrounds
    CHURCHES = "731"  # Churches
    SCHOOLS = "732"  # Schools
    CHARITABLE = "733"  # Charitable
    # Industrial
    INDUSTRIAL = "710"  # Industrial
    # Other
    OTHER = "840"  # Other


class CRSConfig(BaseModel):
    """Coordinate Reference System configuration."""

    projected: str = Field(
        default="EPSG:2263", description="Projected CRS for generation (e.g., State Plane)"
    )
    geographic: str = Field(default="EPSG:4326", description="Geographic CRS for export (WGS84)")

    @field_validator("projected", "geographic")
    @classmethod
    def validate_crs(cls, v: str) -> str:
        """Validate that the CRS value is an EPSG code.

        Args:
            v: The CRS string to validate.

        Returns:
            The validated CRS string.

        Raises:
            ValueError: If the string does not start with ``EPSG:``.
        """
        if not v.startswith("EPSG:"):
            raise ValueError("CRS must be EPSG code (e.g., EPSG:2263)")
        return v


class ExtentConfig(BaseModel):
    """Bounding box in projected CRS coordinates."""

    minx: float
    maxx: float
    miny: float
    maxy: float

    @property
    def width(self) -> float:
        """Width of the extent bounding box in CRS units."""
        return self.maxx - self.minx

    @property
    def height(self) -> float:
        """Height of the extent bounding box in CRS units."""
        return self.maxy - self.miny

    @property
    def area_sqm(self) -> float:
        """Area of the extent bounding box in square metres."""
        return self.width * self.height

    @property
    def area_sqkm(self) -> float:
        """Area of the extent bounding box in square kilometres."""
        return self.area_sqm / 1_000_000


class StreetHierarchyLevelConfig(BaseModel):
    """Configuration for one level of street hierarchy."""

    target_length_km: float = Field(default=0.0, ge=0, description="Target total length in km")
    spacing_m: float = Field(
        default=50.0, gt=0, description="Typical spacing between parallel streets"
    )
    road_class: RoadClass
    speed_mph: int = Field(ge=5, le=80)
    lanes: int = Field(default=2, ge=1, le=6)
    divided: bool = False


class StreetHierarchyConfig(BaseModel):
    """Complete street hierarchy configuration."""

    arterial: StreetHierarchyLevelConfig
    collector: StreetHierarchyLevelConfig
    local: StreetHierarchyLevelConfig
    cul_de_sac: StreetHierarchyLevelConfig

    def total_target_km(self) -> float:
        """Sum of the target street length across all hierarchy levels.

        Returns:
            Total target length in km across arterial, collector, and local levels.
        """
        return (
            self.arterial.target_length_km
            + self.collector.target_length_km
            + self.local.target_length_km
        )


class ZoningTypeConfig(BaseModel):
    """Configuration for one land use zone type."""

    proportion: float = Field(ge=0, le=1)
    min_parcel_sqm: float = Field(gt=0)
    max_parcel_sqm: float = Field(gt=0)
    setback_m: float = Field(ge=0)
    building_coverage: float = Field(ge=0, le=1)
    floors: list[int] = Field(min_length=1)
    building_type_weights: dict[str, float] | None = Field(
        default=None,
        description="Relative weights for building_type choice in this zone "
        "(e.g. residential: {house: 6, apartment: 2}); null = uniform over the default type list",
    )

    @field_validator("max_parcel_sqm")
    @classmethod
    def max_gt_min(cls, v: float, info) -> float:
        """Validate that max_parcel_sqm is greater than min_parcel_sqm.

        Args:
            v: The max_parcel_sqm value being validated.
            info: Pydantic validation info containing other field data.

        Returns:
            The validated max_parcel_sqm value.

        Raises:
            ValueError: If max_parcel_sqm is not greater than min_parcel_sqm.
        """
        if "min_parcel_sqm" in info.data and v <= info.data["min_parcel_sqm"]:
            raise ValueError("max_parcel_sqm must be > min_parcel_sqm")
        return v

    @field_validator("building_type_weights")
    @classmethod
    def weights_valid(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        """Validate that building type weights are non-negative and positive total.

        Args:
            v: The building_type_weights dict, or None.

        Returns:
            The validated weights dict, or None.

        Raises:
            ValueError: If any weight is negative or the total is not positive.
        """
        if v is None:
            return v
        if any(w < 0 for w in v.values()):
            raise ValueError("building_type_weights must be >= 0")
        if sum(v.values()) <= 0:
            raise ValueError("building_type_weights must have a positive total")
        return v


class ZoningConfig(BaseModel):
    """Land use zoning configuration."""

    residential: ZoningTypeConfig
    commercial: ZoningTypeConfig
    industrial: ZoningTypeConfig
    civic: ZoningTypeConfig

    @field_validator("residential", "commercial", "industrial", "civic", mode="after")
    @classmethod
    def proportions_sum_to_one(cls, v: ZoningTypeConfig, _info) -> ZoningTypeConfig:
        """Validate that zoning proportions sum to 1.0 (mode="after" stub).

        The actual validation is deferred to ``validate_proportions`` which
        runs after all four zone fields are parsed. This stub exists so the
        validator is registered for all four zone fields.

        Args:
            v: The ZoningTypeConfig being validated.
            info: Pydantic validation info.

        Returns:
            The validated ZoningTypeConfig value unchanged.
        """
        # Validation happens at model level after all fields parsed
        return v

    def validate_proportions(self) -> None:
        """Validate that residential + commercial + industrial + civic = 1.0.

        Raises:
            ValueError: If the sum of proportions is not within 0.001 of 1.0.
        """
        total = (
            self.residential.proportion
            + self.commercial.proportion
            + self.industrial.proportion
            + self.civic.proportion
        )
        if abs(total - 1.0) > 0.001:
            raise ValueError(f"Zoning proportions must sum to 1.0, got {total}")


class HydrologyConfig(BaseModel):
    """Hydrology (water features) configuration."""

    enabled: bool = True
    stream_count: int = Field(default=1, ge=0, le=5)
    min_width_m: float = Field(default=10, gt=0)
    max_width_m: float = Field(default=50, gt=0)


class AddressingScheme(StrEnum):
    """Address range assignment scheme used for synthetic house numbering.

    GRID_QUADRANT: quadrant-based numbering from the town center.
    MILE_MARKER: milepost-based numbering along centerlines.
    SEQUENTIAL: simple sequential numbering.
    """

    GRID_QUADRANT = "grid_quadrant"
    MILE_MARKER = "mile_marker"
    SEQUENTIAL = "sequential"


class AddressingConfig(BaseModel):
    """Address range and point configuration."""

    scheme: AddressingScheme = AddressingScheme.GRID_QUADRANT
    quadrant_origin: Literal["center", "sw", "nw", "se", "ne"] = "center"
    base_interval: int = Field(default=100, ge=10, le=1000)
    parity: Literal["even_odd", "all_even", "all_odd"] = "even_odd"


class SchoolConfig(BaseModel):
    """Configuration for school layer generation."""

    enabled: bool = True
    count_per_zone: int = Field(default=1, ge=0, le=10)
    min_students: int = Field(default=100, ge=1)
    max_students: int = Field(default=2000, ge=1)


class OperationalConfig(BaseModel):
    """Operational layers (CAD/Dispatch) configuration."""

    psap_count: int = Field(default=1, ge=1, le=5)
    fire_stations: int = Field(default=2, ge=1, le=10)
    police_stations: int = Field(default=1, ge=1, le=10)
    ems_stations: int = Field(default=2, ge=1, le=10)
    hospitals: int = Field(default=1, ge=1, le=5)
    response_zones_per_service: int = Field(default=4, ge=1, le=20)
    schools: SchoolConfig = Field(default_factory=SchoolConfig)


class TerrainConfig(BaseModel):
    """Terrain & DEM configuration (see synthgis.terrain.TerrainModel)."""

    dem_path: str | None = Field(
        default=None, description="Path to input DEM (GeoTIFF); null = flat terrain"
    )
    max_grade_pct: float = Field(
        default=8.0, ge=0, description="Maximum street grade (%); 0 = no constraint"
    )
    derive_hydrology_from_dem: bool = Field(
        default=False,
        description="Derive streams from DEM flow accumulation (reserved; not yet wired)",
    )
    flow_accum_threshold: int = Field(default=1000, ge=1)
    slope_threshold_deg: float = Field(
        default=15.0, ge=0, description="Max slope for development (reserved; not yet wired)"
    )


class H3Config(BaseModel):
    """H3 spatial indexing configuration (see synthgis.h3_index.H3Indexer)."""

    enabled: bool = False
    resolution: int = Field(default=9, ge=0, le=15, description="H3 resolution (9 = ~174m edge)")
    zones_as_h3: bool = Field(default=False, description="Export response zones as H3 cells")
    isochrones_as_h3: bool = Field(
        default=False, description="Export isochrones as H3 aggregation (reserved; not yet wired)"
    )


class Buildings3DConfig(BaseModel):
    """3D building generation configuration (NENA-REQ-003.1; --3d CLI flag overrides enabled)."""

    enabled: bool = False
    floor_height_m: float = Field(default=3.0, gt=0)
    roof_type_by_zone: dict[str, str] = Field(
        default_factory=lambda: {
            "residential": "gabled",
            "commercial": "flat",
            "industrial": "flat",
            "civic": "hipped",
        }
    )
    roof_pitch_deg: float = Field(default=30.0, ge=0, le=90)
    eaves_overhang_m: float = Field(default=0.5, ge=0)
    include_interior: bool = False


class ServiceEndpointConfig(BaseModel):
    """Host/port for one HTTP service (routing or LoST)."""

    enabled: bool = False
    host: str = "0.0.0.0"
    port: int = Field(default=8000, ge=1, le=65535)


class ServicesConfig(BaseModel):
    """Service API configuration.

    Parsed/validated here for completeness; the serve-* CLI flags remain
    authoritative today (no --config option on serve commands yet).
    """

    routing: ServiceEndpointConfig = Field(default_factory=lambda: ServiceEndpointConfig(port=8000))
    lost: ServiceEndpointConfig = Field(default_factory=lambda: ServiceEndpointConfig(port=8001))


class MixedUseConfig(BaseModel):
    """Mixed-use buildings: retail/commercial ground floors with
    residential (apartment) floors above, in the same building.

    Applies to commercial-zone buildings: with probability ``share`` a
    commercial building becomes ``building_type="mixed_use"`` with
    ``commercial_floors`` retail floors at the base and
    ``residential_floors`` (chosen from the list) above. The building
    keeps ``zone_type="commercial"``; the split is recorded in the
    ``residential_floors``/``commercial_floors`` columns and counted
    accordingly by the population estimator.
    """

    enabled: bool = Field(default=False)
    share: float = Field(
        default=0.3,
        ge=0,
        le=1,
        description="Fraction of commercial buildings converted to mixed-use",
    )
    commercial_floors: int = Field(
        default=1, ge=1, le=5, description="Retail/commercial floors at the base"
    )
    residential_floors: list[int] = Field(
        default_factory=lambda: [2, 3, 4],
        description="Choices for residential floors above the retail base",
    )


class FeatureKind(StrEnum):
    """Named place features placed as building clusters on whole blocks."""

    UNIVERSITY = "university"
    INDUSTRIAL_PARK = "industrial_park"
    CORPORATE_CAMPUS = "corporate_campus"
    BUSINESS_PARK = "business_park"
    RESEARCH_PARK = "research_park"
    HOSPITAL_CAMPUS = "hospital_campus"
    SHOPPING_CENTER = "shopping_center"
    COUNTY_SEAT = "county_seat"
    CIVIC_CENTER = "civic_center"


class FeatureConfig(BaseModel):
    """One named feature (university, industrial park, corporate campus…).

    The feature occupies whole street blocks (a contiguous cluster whose
    combined area approximates ``area_sqm``) and its buildings are placed
    inside that footprint instead of the normal per-parcel buildings.
    ``building_count``/``area_sqm`` are both optional — per-kind defaults
    apply (see ``synthgis.features.FEATURE_PROFILES``). ``students``
    (university) / ``employees`` (workplace features) set the daytime
    occupancy recorded on the feature's buildings.
    """

    type: FeatureKind
    name: str | None = Field(
        default=None, description="Display name (defaults to a generated '<Town> <Kind>')"
    )
    enabled: bool = Field(default=True)
    count: int = Field(
        default=1, ge=1, le=10, description="How many instances of this feature to place"
    )
    area_sqm: float | None = Field(
        default=None, gt=0, description="Approximate site area to occupy (whole blocks)"
    )
    building_count: int | None = Field(
        default=None, ge=1, description="Number of buildings on the site"
    )
    floors: list[int] | None = Field(
        default=None,
        description="Floor choices for feature buildings (per-kind defaults otherwise)",
    )
    students: int | None = Field(
        default=None, ge=0, description="Enrolled students (university); feeds daytime population"
    )
    employees: int | None = Field(
        default=None,
        ge=0,
        description="Target employees (workplace features); feeds daytime population",
    )


class PopulationConfig(BaseModel):
    """Target-population generation.

    When ``target`` is set, ``generate`` (a) optionally pre-scales the
    town extent by a dry-run estimate so parcel counts roughly match,
    then (b) calibrates building types/floors so the units-method
    population estimate lands within ``tolerance`` of the target. The
    achieved estimate and whether the target was met are recorded in
    the GeoPackage metadata. CLI ``--population-target`` overrides
    ``target``.
    """

    target: int | None = Field(
        default=None, gt=0, description="Approximate resident population to generate for"
    )
    tolerance: float = Field(
        default=0.15, ge=0, le=0.9, description="Accepted relative deviation from target"
    )
    auto_scale_extent: bool = Field(
        default=True,
        description=(
            "Dry-run the parcel/building pipeline and scale the extent "
            "toward the target before generating"
        ),
    )


class OutputConfig(BaseModel):
    """Output configuration."""

    geopackage: str = "output/synthetic_town.gpkg"
    postgis_dump: str = "output/synthetic_town.sql"
    include_metadata_layer: bool = True


class MetadataConfig(BaseModel):
    """Metadata for the synthetic town."""

    name: str = "Synthville"
    state: str = "SY"
    county: str = "Synthetic County"
    municipality: str = "Synthville"
    nguid_domain: str = "synthgis.local"
    disclaimer: str = "SYNTHETIC DATA - NOT FOR OPERATIONAL USE"
    license: str = "CC-BY-4.0"
    generation_date: str = Field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")


class TownSpec(BaseModel):
    """Complete town specification — root configuration object."""

    metadata: MetadataConfig = Field(default_factory=MetadataConfig)
    crs: CRSConfig = Field(default_factory=CRSConfig)
    extent: ExtentConfig
    street_hierarchy: StreetHierarchyConfig
    zoning: ZoningConfig
    hydrology: HydrologyConfig = Field(default_factory=HydrologyConfig)
    terrain: TerrainConfig = Field(default_factory=TerrainConfig)
    h3: H3Config = Field(default_factory=H3Config)
    buildings_3d: Buildings3DConfig = Field(default_factory=Buildings3DConfig)
    services: ServicesConfig = Field(default_factory=ServicesConfig)
    addressing: AddressingConfig = Field(default_factory=AddressingConfig)
    mixed_use: MixedUseConfig = Field(default_factory=MixedUseConfig)
    features: list[FeatureConfig] = Field(default_factory=list)
    population: PopulationConfig = Field(default_factory=PopulationConfig)
    operational: OperationalConfig = Field(default_factory=OperationalConfig)
    esn_psap_msag: EsnPsapMsagConfig = Field(default_factory=EsnPsapMsagConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    seed: int | None = Field(default=None, description="Master RNG seed (None = random)")

    @field_validator("zoning", mode="after")
    @classmethod
    def validate_zoning_proportions(cls, v: ZoningConfig) -> ZoningConfig:
        """Validate zoning proportions sum to 1.0 at model level.

        Args:
            v: The validated ZoningConfig.

        Returns:
            The validated ZoningConfig.

        Raises:
            ValueError: If proportions do not sum to 1.0.
        """
        v.validate_proportions()
        return v

    @classmethod
    def from_yaml(cls, path: str | Path) -> TownSpec:
        """Load and validate town specification from YAML file."""
        return parse_yaml_file_as(cls, path)

    def to_yaml(self, path: str | Path) -> None:
        """Write specification to YAML file.

        Uses JSON mode so enum values serialize as plain strings that
        ``from_yaml`` can read back (``model_dump()`` alone emits Python
        enum tags that the YAML loader rejects).
        """
        import yaml

        with open(path, "w") as f:
            yaml.dump(self.model_dump(mode="json"), f, sort_keys=False, default_flow_style=False)


# Convenience function for loading config
def load_town_spec(path: str | Path) -> TownSpec:
    """Load town specification from YAML file."""
    return TownSpec.from_yaml(path)
