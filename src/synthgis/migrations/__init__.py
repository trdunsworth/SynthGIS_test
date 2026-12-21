"""
SynthGIS PostGIS Migration Scripts.

Provides versioned schema migrations for PostGIS database.
Each migration is a separate SQL file with up/down functions.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent

# Migration registry: (version, name, up_function, down_function)
MIGRATIONS: list[tuple[str, str, Callable, Callable]] = []


def register_migration(version: str, name: str):
    """Decorator to register a migration function.

    The decorated function should return a tuple of ``(up_sql, down_sql)``
    strings that are executed against the database connection.

    Args:
        version: Migration version identifier (e.g. ``"001"``).
        name: Human-readable migration name.

    Returns:
        A decorator that registers the migration.
    """

    def decorator(func):
        """Register the migration function's up/down SQL.

        The decorated function should return a tuple of ``(up_sql, down_sql)``
        strings that are executed against the database connection.
        """
        # The function should return (up_sql, down_sql)
        up_sql, down_sql = func()
        MIGRATIONS.append(
            (
                version,
                name,
                lambda conn: execute_sql(conn, up_sql),
                lambda conn: execute_sql(conn, down_sql),
            )
        )
        return func

    return decorator


def execute_sql(conn, sql: str) -> None:
    """Execute SQL statements against a connection, handling multiple statements.

    Splits the SQL by semicolons while correctly handling PostgreSQL function
    bodies delimited by ``$$``.

    Args:
        conn: A database connection object with a ``cursor`` method.
        sql: SQL text to execute (may contain multiple statements).
    """
    cursor = conn.cursor()
    # Split by semicolon, but be careful with function bodies
    statements = []
    current = []
    in_function = False
    for line in sql.split("\n"):
        stripped = line.strip()
        if stripped.startswith("CREATE OR REPLACE FUNCTION") or stripped.startswith(
            "CREATE FUNCTION"
        ):
            in_function = True
        current.append(line)
        if stripped.endswith(";") and not in_function:
            statements.append("\n".join(current))
            current = []
        elif stripped == "$$" and in_function:
            in_function = False
            current.append(line)
            if len(current) > 1 and current[-2].strip().endswith(";"):
                statements.append("\n".join(current))
                current = []
    for stmt in statements:
        if stmt.strip():
            cursor.execute(stmt)


# ─────────────────────────────────────────────────────────────────────────────
# Migration 001: Initial versioning schema
# ─────────────────────────────────────────────────────────────────────────────


@register_migration("001", "initial_versioning_schema")
def migration_001():
    """Create the initial versioning schema tables.

    Creates ``synthgis_version``, ``synthgis_changelog``, and ``synthgis_tags``
    tables with indexes for version tracking and changelog queries.
    """
    up = """
-- SynthGIS Versioning Schema
-- Creates tables for tracking town versions and changelogs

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
    down = """
DROP TABLE IF EXISTS synthgis_tags;
DROP TABLE IF EXISTS synthgis_changelog;
DROP TABLE IF EXISTS synthgis_version;
"""
    return up, down


# ─────────────────────────────────────────────────────────────────────────────
# Migration 002: Add version tracking to NENA layers
# ─────────────────────────────────────────────────────────────────────────────


@register_migration("002", "add_layer_version_columns")
def migration_002():
    """Add version tracking columns to all NENA layers.

    Adds ``synthgis_version``, ``synthgis_change_id``, and
    ``synthgis_timestamp`` columns to every NENA layer table that exists,
    enabling per-layer version tracking.
    """
    up = """
-- Add version tracking columns to NENA layers
-- This allows tracking which version of town data each layer corresponds to

DO $$
DECLARE
    layer_name TEXT;
    layer_names TEXT[] := ARRAY[
        'RoadCenterLine', 'SiteStructureAddressPoint', 'PsapPolygon',
        'FirePolygon', 'PolicePolygon', 'EmsPolygon', 'ProvisioningPolygon',
        'CoastGuardPolygon', 'PoisonControlPolygon', 'A1Polygon', 'A2Polygon',
        'A3Polygon', 'A4Polygon', 'A5Polygon', 'RailroadCenterLine',
        'HydrologyLine', 'HydrologyPolygon', 'LocationMarkerPoint',
        'DistanceMarkerPoint', 'SiteStructureAddressPolygon', 'SchoolPolygon',
        'FireStationPoint', 'PoliceStationPoint', 'EmsStationPoint',
        'HospitalPoint', 'FireZonePolygon', 'PoliceZonePolygon',
        'EmsZonePolygon', 'FireRunCard', 'PoliceRunCard', 'EmsRunCard',
        'Parcel', 'BuildingFootprint', 'Building3D',
        'FireZoneH3Polygon', 'PoliceZoneH3Polygon', 'EmsZoneH3Polygon'
    ];
BEGIN
    FOREACH layer_name IN ARRAY layer_names
    LOOP
        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = layer_name) THEN
            -- Add version columns if they don't exist
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = layer_name AND column_name = 'synthgis_version'
            ) THEN
                EXECUTE format(
                    'ALTER TABLE %I ADD COLUMN synthgis_version VARCHAR(50)',
                    layer_name,
                );
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = layer_name AND column_name = 'synthgis_change_id'
            ) THEN
                EXECUTE format(
                    'ALTER TABLE %I ADD COLUMN synthgis_change_id VARCHAR(8)',
                    layer_name,
                );
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = layer_name AND column_name = 'synthgis_timestamp'
            ) THEN
                EXECUTE format(
                    'ALTER TABLE %I ADD COLUMN synthgis_timestamp '
                    'TIMESTAMP WITH TIME ZONE',
                    layer_name,
                );
            END IF;
        END IF;
    END LOOP;
END $$;
"""
    down = """
DO $$
DECLARE
    layer_name TEXT;
    layer_names TEXT[] := ARRAY[
        'RoadCenterLine', 'SiteStructureAddressPoint', 'PsapPolygon',
        'FirePolygon', 'PolicePolygon', 'EmsPolygon', 'ProvisioningPolygon',
        'CoastGuardPolygon', 'PoisonControlPolygon', 'A1Polygon', 'A2Polygon',
        'A3Polygon', 'A4Polygon', 'A5Polygon', 'RailroadCenterLine',
        'HydrologyLine', 'HydrologyPolygon', 'LocationMarkerPoint',
        'DistanceMarkerPoint', 'SiteStructureAddressPolygon', 'SchoolPolygon',
        'FireStationPoint', 'PoliceStationPoint', 'EmsStationPoint',
        'HospitalPoint', 'FireZonePolygon', 'PoliceZonePolygon',
        'EmsZonePolygon', 'FireRunCard', 'PoliceRunCard', 'EmsRunCard',
        'Parcel', 'BuildingFootprint', 'Building3D',
        'FireZoneH3Polygon', 'PoliceZoneH3Polygon', 'EmsZoneH3Polygon'
    ];
BEGIN
    FOREACH layer_name IN ARRAY layer_names
    LOOP
        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = layer_name) THEN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = layer_name AND column_name = 'synthgis_version'
            ) THEN
                EXECUTE format('ALTER TABLE %I DROP COLUMN IF EXISTS synthgis_version', layer_name);
            END IF;
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = layer_name AND column_name = 'synthgis_change_id'
            ) THEN
                EXECUTE format(
                    'ALTER TABLE %I DROP COLUMN IF EXISTS synthgis_change_id',
                    layer_name,
                );
            END IF;
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = layer_name AND column_name = 'synthgis_timestamp'
            ) THEN
                EXECUTE format(
                    'ALTER TABLE %I DROP COLUMN IF EXISTS synthgis_timestamp',
                    layer_name,
                );
            END IF;
        END IF;
    END LOOP;
END $$;
"""
    return up, down


# ─────────────────────────────────────────────────────────────────────────────
# Migration 003: Add QGIS diff layer support
# ─────────────────────────────────────────────────────────────────────────────


@register_migration("003", "add_diff_layer_support")
def migration_003():
    """Add QGIS diff layer support views and functions.

    Creates a ``generate_layer_diff`` database function and a
    ``synthgis_town_versions`` view for comparing town versions and
    generating QGIS diff layers.
    """
    up = """
-- Create views for QGIS diff layer generation
-- These views show differences between versions of layers

-- Function to generate diff between two versions
CREATE OR REPLACE FUNCTION generate_layer_diff(
    p_town_name VARCHAR,
    p_layer_name VARCHAR,
    p_from_version VARCHAR,
    p_to_version VARCHAR
) RETURNS TABLE (
    feature_id BIGINT,
    action VARCHAR,  -- 'insert', 'update', 'delete'
    geometry GEOMETRY,
    properties JSONB,
    old_properties JSONB
) AS $$
DECLARE
    from_table TEXT;
    to_table TEXT;
BEGIN
    -- This is a template - actual implementation would use dynamic SQL
    -- to compare features between two version-specific tables
    RETURN QUERY SELECT
        0::BIGINT AS feature_id,
        'placeholder'::VARCHAR AS action,
        NULL::GEOMETRY AS geometry,
        '{}'::JSONB AS properties,
        '{}'::JSONB AS old_properties
    WHERE FALSE;
END;
$$ LANGUAGE plpgsql;

-- View to list all available versions for a town
CREATE OR REPLACE VIEW synthgis_town_versions AS
SELECT
    town_name,
    version,
    base_version,
    tags,
    created_at,
    (SELECT COUNT(*) FROM synthgis_changelog c
     WHERE c.town_name = v.town_name AND c.version = v.version) AS changelog_count
FROM synthgis_version v
ORDER BY town_name, created_at DESC;
"""
    down = """
DROP VIEW IF EXISTS synthgis_town_versions;
DROP FUNCTION IF EXISTS generate_layer_diff(VARCHAR, VARCHAR, VARCHAR, VARCHAR);
"""
    return up, down


# ─────────────────────────────────────────────────────────────────────────────
# Migration runner
# ─────────────────────────────────────────────────────────────────────────────


def run_migrations(conn, target_version: str | None = None, direction: str = "up") -> list[str]:
    """Run migrations up to target_version (or all if None).

    Args:
        conn: Database connection.
        target_version: Stop at this version (exclusive). If None, run all.
        direction: ``"up"`` to apply, ``"down"`` to revert.

    Returns:
        List of applied migration names.
    """
    applied = []

    # Create migration tracking table
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS synthgis_migrations (
                version VARCHAR(50) PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                applied_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                direction VARCHAR(10) DEFAULT 'up'
            )
        """)
        conn.commit()

    # Get already applied migrations
    with conn.cursor() as cur:
        cur.execute("SELECT version FROM synthgis_migrations WHERE direction = 'up'")
        applied_versions = {row[0] for row in cur.fetchall()}

    # Filter migrations to run
    migrations_to_run = []
    for version, name, up_fn, down_fn in MIGRATIONS:
        if target_version and version > target_version:
            break
        if version not in applied_versions:
            migrations_to_run.append((version, name, up_fn if direction == "up" else down_fn))

    # Run migrations
    for version, name, fn in migrations_to_run:
        with conn.cursor() as cur:
            fn(conn)
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO synthgis_migrations (version, name, direction) VALUES (%s, %s, %s)",
                (version, name, direction),
            )
        conn.commit()
        applied.append(version)

    return applied


def rollback_migration(conn, version: str) -> bool:
    """Rollback a specific migration."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT name FROM synthgis_migrations WHERE version = %s AND direction = 'up'",
            (version,),
        )
        row = cur.fetchone()
        if not row:
            return False

        row[0]

        # Find and run down migration
        for v, _n, _up_fn, down_fn in MIGRATIONS:
            if v == version:
                down_fn(conn)
                break

        # Remove from migrations table
        cur.execute("DELETE FROM synthgis_migrations WHERE version = %s", (version,))
        conn.commit()
        return True

    return False


def get_migration_status(conn) -> list[dict]:
    """Get status of all migrations."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT m.version, m.name, m.applied_at, m.direction,
                   CASE WHEN m.version = latest.version THEN true ELSE false END as is_latest
            FROM synthgis_migrations m
            LEFT JOIN (
                SELECT MAX(version) as version FROM synthgis_migrations WHERE direction = 'up'
            ) latest ON true
            ORDER BY m.version
        """)
        return [
            {
                "version": row[0],
                "name": row[1],
                "applied_at": row[2],
                "direction": row[3],
                "is_latest": row[4],
            }
            for row in cur.fetchall()
        ]
