"""
SynthGIS Versioning System.

Provides semantic versioning for synthetic towns, changelog management,
and GeoPackage/PostGIS persistence with version tracking.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from packaging.version import Version, parse as parse_version


class ChangeType(Enum):
    """Type of change in a version."""
    MAJOR = "major"          # Breaking changes to schema/data structure
    MINOR = "minor"          # New features, layers, or significant data additions
    PATCH = "patch"          # Bug fixes, small corrections
    METADATA = "metadata"    # Metadata-only changes (no data changes)


class ChangeCategory(Enum):
    """Category of change."""
    SCHEMA = "schema"              # Layer/field additions/removals
    DATA = "data"                  # Feature additions/modifications/deletions
    CONFIG = "config"              # TownSpec/configuration changes
    METADATA = "metadata"          # Metadata-only updates
    CRS = "crs"                    # CRS/projection changes
    EXTENT = "extent"              # Geographic extent changes
    SCENARIO = "scenario"          # Scenario/what-if analysis changes
    EXPANSION = "expansion"        # Town expansion changes
    SIMULATION = "simulation"      # Growth simulation changes


@dataclass(slots=True)
class ChangeEntry:
    """A single change entry in the changelog."""
    id: str = field(default_factory=lambda: str(uuid4())[:8])
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")
    version: str = "0.0.0"
    change_type: ChangeType = ChangeType.PATCH
    category: ChangeCategory = ChangeCategory.DATA
    description: str = ""
    details: dict = field(default_factory=dict)
    author: str = "synthgis"
    layer_affected: Optional[str] = None
    feature_count_delta: int = 0
    
    def to_dict(self) -> dict:
        """Serialize the change entry to a plain dict.

        Returns:
            A dict with all change entry fields.
        """
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "version": self.version,
            "change_type": self.change_type.value,
            "category": self.category.value,
            "description": self.description,
            "details": self.details,
            "author": self.author,
            "layer_affected": self.layer_affected,
            "feature_count_delta": self.feature_count_delta,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "ChangeEntry":
        """Deserialize a ChangeEntry from a plain dict.

        Args:
            data: A dict with change entry fields.

        Returns:
            A new ChangeEntry instance.
        """
        entry = cls(
            id=data.get("id", str(uuid4())[:8]),
            timestamp=data.get("timestamp", datetime.utcnow().isoformat() + "Z"),
            version=data.get("version", "0.0.0"),
            change_type=ChangeType(data.get("change_type", "patch")),
            category=ChangeCategory(data.get("category", "data")),
            description=data.get("description", ""),
            details=data.get("details", {}),
            author=data.get("author", "synthgis"),
            layer_affected=data.get("layer_affected"),
            feature_count_delta=data.get("feature_count_delta", 0),
        )
        return entry


@dataclass
class TownVersion:
    """Complete version information for a synthetic town."""
    version: str = "1.0.0"
    changelog: list[ChangeEntry] = field(default_factory=list)
    base_version: Optional[str] = None  # Parent version if branched
    tags: dict[str, str] = field(default_factory=dict)  # tag_name -> version
    
    def __post_init__(self):
        self._version_obj = parse_version(self.version)
    
    @property
    def major(self) -> int:
        """Major version component."""
        return self._version_obj.major

    @property
    def minor(self) -> int:
        """Minor version component."""
        return self._version_obj.minor

    @property
    def patch(self) -> int:
        """Patch version component."""
        return self._version_obj.micro
    
    def bump(self, change_type: ChangeType) -> "TownVersion":
        """Create a new version with bumped version number."""
        if change_type == ChangeType.MAJOR:
            new_version = f"{self.major + 1}.0.0"
        elif change_type == ChangeType.MINOR:
            new_version = f"{self.major}.{self.minor + 1}.0"
        else:  # PATCH or METADATA
            new_version = f"{self.major}.{self.minor}.{self.patch + 1}"
        
        new_version_obj = TownVersion(version=new_version)
        new_version_obj.changelog = self.changelog.copy()
        new_version_obj.base_version = self.version
        new_version_obj.tags = self.tags.copy()
        return new_version_obj
    
    def add_change(self, entry: ChangeEntry) -> None:
        """Add a change entry to the changelog."""
        entry.version = self.version
        self.changelog.append(entry)
    
    def tag(self, tag_name: str) -> None:
        """Tag the current version."""
        self.tags[tag_name] = self.version
    
    def get_changes_since(self, version: str) -> list[ChangeEntry]:
        """Get all changes since (and including) a given version."""
        target = parse_version(version)
        result = []
        for entry in self.changelog:
            entry_ver = parse_version(entry.version)
            if entry_ver >= target:
                result.append(entry)
        return result
    
    def to_dict(self) -> dict:
        """Serialize the town version to a plain dict.

        Returns:
            A dict with version, base_version, tags, and changelog entries.
        """
        return {
            "version": self.version,
            "base_version": self.base_version,
            "tags": self.tags,
            "changelog": [e.to_dict() for e in self.changelog],
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> "TownVersion":
        """Deserialize a TownVersion from a plain dict.

        Args:
            data: A dict with version, base_version, tags, and changelog fields.

        Returns:
            A new TownVersion instance.
        """
        version = cls(
            version=data.get("version", "1.0.0"),
            base_version=data.get("base_version"),
            tags=data.get("tags", {}),
        )
        version.changelog = [ChangeEntry.from_dict(e) for e in data.get("changelog", [])]
        return version


class VersionManager:
    """Manages versioning for a synthetic town."""
    
    def __init__(self, town_dir: Path):
        self.town_dir = Path(town_dir)
        self.version_file = self.town_dir / ".synthgis_version"
        self.version: Optional[TownVersion] = None
    
    def init(self, version: str = "1.0.0", base_version: Optional[str] = None) -> TownVersion:
        """Initialize version tracking for a town."""
        self.version = TownVersion(version=version, base_version=base_version)
        self.save()
        return self.version
    
    def load(self) -> Optional[TownVersion]:
        """Load version from disk."""
        if self.version_file.exists():
            with open(self.version_file) as f:
                data = json.load(f)
            self.version = TownVersion.from_dict(data)
        return self.version
    
    def save(self) -> None:
        """Save version to disk."""
        if self.version:
            self.version_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.version_file, "w") as f:
                json.dump(self.version.to_dict(), f, indent=2)
    
    def bump_version(self, change_type: ChangeType) -> TownVersion:
        """Bump version and save."""
        if not self.version:
            raise ValueError("Version not initialized. Call init() or load() first.")
        self.version = self.version.bump(change_type)
        self.save()
        return self.version
    
    def add_change(self, entry: ChangeEntry) -> None:
        """Add a change entry and save."""
        if not self.version:
            raise ValueError("Version not initialized.")
        self.version.add_change(entry)
        self.save()
    
    def tag_version(self, tag_name: str) -> None:
        """Tag current version."""
        if not self.version:
            raise ValueError("Version not initialized.")
        self.version.tag(tag_name)
        self.save()
    
    def get_version_info(self) -> dict:
        """Get complete version information."""
        if not self.version:
            return {"error": "Version not initialized"}
        info = self.version.to_dict()
        info["version_file"] = str(self.version_file)
        return info


def create_version_metadata(version: TownVersion) -> dict:
    """Create metadata dict for embedding in GeoPackage."""
    return {
        "synthgis_version": version.version,
        "synthgis_base_version": version.base_version,
        "synthgis_tags": version.tags,
        "synthgis_changelog_count": len(version.changelog),
        "synthgis_latest_change": version.changelog[-1].to_dict() if version.changelog else None,
    }


def apply_version_to_gpkg(gpkg_path: Path, version: TownVersion) -> None:
    """Write version metadata to GeoPackage."""
    import pyogrio
    import geopandas as gpd
    
    # Create version table
    version_gdf = gpd.GeoDataFrame({
        "key": ["version", "base_version", "tags", "changelog"],
        "value": [
            version.version,
            version.base_version or "",
            json.dumps(version.tags),
            json.dumps([e.to_dict() for e in version.changelog]),
        ],
    }, geometry=None, crs=None)
    
    pyogrio.write_dataframe(
        version_gdf,
        Path(version.version),
        layer="version",
        driver="GPKG",
        append=True,
    )


# PostGIS schema for versioning
POSTGIS_VERSION_SCHEMA = """
-- SynthGIS Versioning Schema
-- Run this in your PostGIS database to create versioning tables

CREATE TABLE IF NOT EXISTS synthgis_version (
    id BIGSERIAL PRIMARY KEY,
    town_name VARCHAR(255) NOT NULL,
    version VARCHAR(50) NOT NULL,
    base_version VARCHAR(50),
    tags JSONB DEFAULT '{}',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(town_name, version)
);

CREATE TABLE IF NOT EXISTS synthgis_changelog (
    id BIGSERIAL PRIMARY KEY,
    town_name VARCHAR(255) NOT NULL,
    version VARCHAR(50) NOT NULL,
    change_id VARCHAR(8) NOT NULL,
    timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
    change_type VARCHAR(20) NOT NULL,
    category VARCHAR(20) NOT NULL,
    description TEXT NOT NULL,
    details JSONB DEFAULT '{}',
    author VARCHAR(100),
    layer_affected VARCHAR(100),
    feature_count_delta INTEGER DEFAULT 0,
    UNIQUE(town_name, version, change_id)
);

CREATE INDEX IF NOT EXISTS idx_changelog_town_version 
    ON synthgis_changelog(town_name, version);
CREATE INDEX IF NOT EXISTS idx_changelog_timestamp 
    ON synthgis_changelog(timestamp);

-- Tags table
CREATE TABLE IF NOT EXISTS synthgis_tags (
    id BIGSERIAL PRIMARY KEY,
    town_name VARCHAR(255) NOT NULL,
    tag_name VARCHAR(100) NOT NULL,
    version VARCHAR(50) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(town_name, tag_name)
);
"""


def init_postgis_versioning(conn, town_name: str, version: TownVersion) -> None:
    """Initialize versioning tables in PostGIS."""
    cursor = conn.cursor()
    
    # Create tables (idempotent)
    cursor.execute(POSTGIS_VERSION_SCHEMA)
    
    # Insert initial version
    cursor.execute("""
        INSERT INTO synthgis_version (town_name, version, base_version, tags)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (town_name, version) DO UPDATE SET
            base_version = EXCLUDED.base_version,
            tags = EXCLUDED.tags
    """, (
        town_name,
        version.version,
        version.base_version,
        json.dumps(version.tags),
    ))
    
    # Insert changelog entries
    for entry in version.changelog:
        cursor.execute("""
            INSERT INTO synthgis_changelog 
            (town_name, version, change_id, timestamp, change_type, category, 
             description, details, author, layer_affected, feature_count_delta)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (town_name, version, change_id) DO NOTHING
        """, (
            town_name,
            entry.version,
            entry.id,
            entry.timestamp,
            entry.change_type.value,
            entry.category.value,
            entry.description,
            json.dumps(entry.details),
            entry.author,
            entry.layer_affected,
            entry.feature_count_delta,
        ))
    
    # Insert tags
    for tag_name, tag_version in version.tags.items():
        cursor.execute("""
            INSERT INTO synthgis_tags (town_name, tag_name, version)
            VALUES (%s, %s, %s)
            ON CONFLICT (town_name, tag_name) DO UPDATE SET version = EXCLUDED.version
        """, (town_name, tag_name, tag_version))
    
    conn.commit()