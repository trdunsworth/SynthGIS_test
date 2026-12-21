"""
Procedural street network generation.

Generates a hierarchical street network:
1. Arterial backbone (grid + organic perturbations)
2. Collector network (connects arterials, forms blocks)
3. Local streets (subdivides blocks, adds cul-de-sacs)

Uses momepy for graph↔GeoDataFrame conversion and topology enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import momepy
import networkx as nx
import numpy as np
import pandas as pd
from pysgn import geo_watts_strogatz_network
from shapely import make_valid, set_precision
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

from ..config import (
    Classification,
    RoadClass,
    SegmentType,
    StreetHierarchyLevelConfig,
    SurfaceType,
    TownSpec,
)
from ..seeding import SeedState, make_nguid
from .naming import StreetNameGenerator
from .topology import clean_topology


@dataclass(slots=True)
class StreetNetwork:
    """Container for street network at different hierarchy levels."""

    arterials: gpd.GeoDataFrame
    collectors: gpd.GeoDataFrame
    locals: gpd.GeoDataFrame
    combined: gpd.GeoDataFrame
    graph: nx.MultiGraph  # Primal graph (intersections=nodes, segments=edges)
    blocks: gpd.GeoDataFrame  # Polygonized blocks


class StreetNetworkGenerator:
    """Generates hierarchical street network from configuration."""

    def __init__(self, spec: TownSpec, seed_state: SeedState):
        self.spec = spec
        self.seed_state = seed_state
        self.crs = spec.crs.projected
        self.extent = spec.extent
        self.hierarchy = spec.street_hierarchy
        self.domain = spec.metadata.nguid_domain
        self._street_counter = 0

    def generate(self) -> StreetNetwork:
        """Run complete generation pipeline."""
        # Reset street counter for NGUID uniqueness
        self._street_counter = 0
        # 1. Arterial backbone
        arterials = self._generate_arterials()

        # 2. Collector network
        collectors = self._generate_collectors(arterials)

        # 3. Local streets
        locals = self._generate_locals(arterials, collectors)

        # 4. Combine and clean topology
        combined = self._combine_and_clean(arterials, collectors, locals)

        # 5. Build graph and polygonize blocks
        graph = momepy.gdf_to_nx(combined, approach="primal")
        blocks = self._polygonize_blocks(combined)

        # 6. Assign address ranges
        combined = self._assign_address_ranges(combined, blocks)

        return StreetNetwork(
            arterials=arterials,
            collectors=collectors,
            locals=locals,
            combined=combined,
            graph=graph,
            blocks=blocks,
        )

    def _generate_arterials(self) -> gpd.GeoDataFrame:
        """Generate arterial backbone — grid with organic perturbations."""
        rng = self.seed_state.rng("streets.arterial")
        config = self.hierarchy.arterial
        box(self.extent.minx, self.extent.miny, self.extent.maxx, self.extent.maxy)

        lines = []

        # Determine grid spacing
        spacing = config.spacing_m
        width = self.extent.width
        height = self.extent.height

        # Generate roughly N-S and E-W arterials
        num_ns = max(2, int(width / spacing))
        num_ew = max(2, int(height / spacing))

        # N-S arterials
        for i in range(num_ns + 1):
            x = self.extent.minx + (i / max(1, num_ns)) * width
            # Add organic perturbation (clamped inside the extent so the
            # network never spills outside the provisioning boundary)
            x += rng.uniform(-spacing * 0.1, spacing * 0.1)
            x = min(max(x, self.extent.minx), self.extent.maxx)
            line = LineString([(x, self.extent.miny), (x, self.extent.maxy)])
            lines.append(self._make_street_record(line, config, f"Arterial NS {i + 1}", rng))

        # E-W arterials
        for i in range(num_ew + 1):
            y = self.extent.miny + (i / max(1, num_ew)) * height
            y += rng.uniform(-spacing * 0.1, spacing * 0.1)
            y = min(max(y, self.extent.miny), self.extent.maxy)
            line = LineString([(self.extent.minx, y), (self.extent.maxx, y)])
            lines.append(self._make_street_record(line, config, f"Arterial EW {i + 1}", rng))

        # Add diagonal/organic arterials (Watts-Strogatz on grid nodes)
        if len(lines) > 4:
            gdf = gpd.GeoDataFrame(lines, crs=self.crs)
            gdf = self._add_organic_connections(gdf, config, rng)
        else:
            gdf = gpd.GeoDataFrame(lines, crs=self.crs)

        return gdf

    def _generate_collectors(self, arterials: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """Generate collector streets connecting arterials."""
        rng = self.seed_state.rng("streets.collector")
        config = self.hierarchy.collector

        # Build graph from arterials
        art_graph = momepy.gdf_to_nx(arterials, approach="primal")

        # Get arterial intersection nodes (degree > 2 or dead ends)
        arterial_nodes = [n for n, d in art_graph.degree() if d != 2]

        # Use PySGN to generate geospatial Watts-Strogatz network
        # between arterial nodes
        if len(arterial_nodes) < 4:
            return gpd.GeoDataFrame(columns=arterials.columns, crs=self.crs)

        # Create node GeoDataFrame for PySGN
        node_data = []
        for node in arterial_nodes:
            node_data.append({"geometry": Point(node), "node_id": node})
        nodes_gdf = gpd.GeoDataFrame(node_data, crs=self.crs)

        # Generate collector network
        try:
            collector_graph = geo_watts_strogatz_network(
                nodes_gdf,
                k=min(4, len(arterial_nodes) - 1),
                p=0.3,
                constraint=lambda _u, _v: True,  # Allow any connection
                # Seed from our substream: unseeded PySGN broke determinism
                random_state=int(rng.integers(0, 2**31 - 1)),
            )
        except Exception:
            # Fallback: simple grid collectors
            return self._fallback_collectors(config, rng)

        # Convert graph edges to GeoDataFrame
        # PySGN returns integer node indices; look up actual coordinates
        idx_to_pt = {i: nodes_gdf.geometry.iloc[i] for i in range(len(nodes_gdf))}
        collector_lines = []
        for u, v, _data in collector_graph.edges(data=True):
            u_pt = idx_to_pt.get(u)
            v_pt = idx_to_pt.get(v)
            if u_pt is None or v_pt is None:
                continue
            line = LineString([(u_pt.x, u_pt.y), (v_pt.x, v_pt.y)])
            # Only keep if not too close to existing arterial
            if self._far_from_existing(line, arterials, min_dist=50):
                collector_lines.append(
                    self._make_street_record(
                        line, config, f"Collector {len(collector_lines) + 1}", rng
                    )
                )

        if not collector_lines:
            return gpd.GeoDataFrame(columns=arterials.columns, crs=self.crs)

        return gpd.GeoDataFrame(collector_lines, crs=self.crs)

    def _generate_locals(
        self, arterials: gpd.GeoDataFrame, collectors: gpd.GeoDataFrame
    ) -> gpd.GeoDataFrame:
        """Generate local streets within blocks."""
        rng = self.seed_state.rng("streets.local")
        config = self.hierarchy.local
        cul_config = self.hierarchy.cul_de_sac

        # Combine higher-order streets
        higher_order = gpd.GeoDataFrame(
            pd.concat([arterials, collectors], ignore_index=True), crs=self.crs
        )
        higher_order = clean_topology(higher_order)

        # Polygonize to get blocks
        blocks = self._polygonize_blocks(higher_order)

        local_lines = []

        for _, block in blocks.iterrows():
            block_lines = self._subdivide_block(block.geometry, config, cul_config, rng)
            local_lines.extend(block_lines)

        if not local_lines:
            return gpd.GeoDataFrame(columns=arterials.columns, crs=self.crs)

        return gpd.GeoDataFrame(local_lines, crs=self.crs)

    def _subdivide_block(
        self,
        block_poly: Polygon,
        config: StreetHierarchyLevelConfig,
        _cul_config: StreetHierarchyLevelConfig,
        rng: np.random.Generator,
    ) -> list[dict]:
        """Recursively subdivide a block into local streets."""
        lines = []

        # Simple approach: add streets parallel to longest axis
        # at regular spacing until block is filled
        bounds = block_poly.bounds
        width = bounds[2] - bounds[0]
        height = bounds[3] - bounds[1]

        # Determine orientation
        if width > height:
            # Long axis is E-W, add N-S streets
            spacing = config.spacing_m
            num_streets = max(1, int(width / spacing))
            for i in range(1, num_streets):
                x = bounds[0] + (i / (num_streets + 1)) * width
                x += rng.uniform(-spacing * 0.05, spacing * 0.05)
                line = LineString([(x, bounds[1]), (x, bounds[3])])
                clipped = line.intersection(block_poly)
                if clipped.length > 20:  # Minimum length
                    lines.append(
                        self._make_street_record(clipped, config, f"Local {len(lines) + 1}", rng)
                    )
        else:
            # Long axis is N-S, add E-W streets
            spacing = config.spacing_m
            num_streets = max(1, int(height / spacing))
            for i in range(1, num_streets):
                y = bounds[1] + (i / (num_streets + 1)) * height
                y += rng.uniform(-spacing * 0.05, spacing * 0.05)
                line = LineString([(bounds[0], y), (bounds[2], y)])
                clipped = line.intersection(block_poly)
                if clipped.length > 20:
                    lines.append(
                        self._make_street_record(clipped, config, f"Local {len(lines) + 1}", rng)
                    )

        # Add cul-de-sacs at dead ends (simplified)
        # In full implementation, detect dead ends in graph and add cul-de-sacs

        return lines

    def _combine_and_clean(
        self,
        arterials: gpd.GeoDataFrame,
        collectors: gpd.GeoDataFrame,
        locals: gpd.GeoDataFrame,
    ) -> gpd.GeoDataFrame:
        """Combine all levels and clean topology."""
        import pandas as pd

        all_lines = pd.concat([arterials, collectors, locals], ignore_index=True)
        gdf = gpd.GeoDataFrame(all_lines, crs=self.crs)

        # Clean topology: split at intersections, snap, validate
        return clean_topology(gdf)

    def _polygonize_blocks(self, streets: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
        """Polygonize street network to get block polygons."""
        # Ensure topology is clean
        streets = clean_topology(streets)

        # Extract line geometries
        lines = [geom for geom in streets.geometry if not geom.is_empty]

        # Node the lines first: polygonize() only finds rings in a fully
        # noded network, and arterial lines cross without vertices at
        # intersections (unary_union splits at every crossing).
        polygons = list(polygonize(unary_union(lines))) if lines else []

        # Filter: keep only polygons within extent, reasonable size
        extent_box = box(self.extent.minx, self.extent.miny, self.extent.maxx, self.extent.maxy)
        blocks = []
        for poly in polygons:
            poly = make_valid(poly)
            if poly.area > 1000 and poly.area < 1_000_000 and poly.within(extent_box.buffer(10)):
                blocks.append({"geometry": poly, "block_id": len(blocks)})

        if not blocks:
            return gpd.GeoDataFrame(columns=["geometry", "block_id"], crs=self.crs)

        return gpd.GeoDataFrame(blocks, crs=self.crs)

    def _assign_address_ranges(
        self,
        streets: gpd.GeoDataFrame,
        blocks: gpd.GeoDataFrame,
    ) -> gpd.GeoDataFrame:
        """Assign CLDXF-compliant address ranges to street segments.

        Delegates to streets.addressing.assign_address_ranges (honors the
        spec's addressing scheme/parity/base_interval). Previously this
        wrote 0–0 placeholder ranges with fixed E/O parity.
        """
        from .addressing import assign_address_ranges

        return assign_address_ranges(streets, blocks, self.spec, self.seed_state)

    def _make_street_record(
        self,
        geometry: LineString,
        config: StreetHierarchyLevelConfig,
        _base_name: str,
        rng: np.random.Generator,
    ) -> dict:
        """Create a street record with NENA fields."""
        # Generate fictional street name
        name_parts = StreetNameGenerator.generate(rng)
        self._street_counter += 1
        street_id = self._street_counter

        # Map RoadClass to NENA Classification
        rc = config.road_class
        if rc in (RoadClass.INTERSTATE, RoadClass.US_HIGHWAY, RoadClass.STATE_HIGHWAY):
            classification = Classification.PRIMARY.value
        elif rc == RoadClass.COUNTY:
            classification = Classification.SECONDARY.value
        elif rc == RoadClass.LOCAL:
            classification = Classification.TERTIARY.value
        else:
            classification = Classification.UNIMPROVED.value

        # Surface type by road class (Kansas 13-tier distribution)
        if rc in (RoadClass.INTERSTATE, RoadClass.US_HIGHWAY):
            surface = SurfaceType.ASPHALT.value if rng.random() < 0.99 else SurfaceType.GRAVEL.value
        elif rc == RoadClass.STATE_HIGHWAY:
            surface = SurfaceType.ASPHALT.value if rng.random() < 0.90 else SurfaceType.GRAVEL.value
        elif rc == RoadClass.COUNTY or rc == RoadClass.LOCAL:
            surface = rng.choice(
                [SurfaceType.ASPHALT.value, SurfaceType.GRAVEL.value, SurfaceType.SOIL.value],
                p=[0.60, 0.35, 0.05],
            )
        elif rc == RoadClass.PRIVATE:
            surface = rng.choice(
                [SurfaceType.ASPHALT.value, SurfaceType.GRAVEL.value], p=[0.40, 0.60]
            )
        elif rc == RoadClass.RAMP:
            surface = SurfaceType.ASPHALT.value
        elif rc == RoadClass.TRAIL:
            surface = SurfaceType.DIRT.value
        elif rc == RoadClass.ALLEY:
            surface = rng.choice(
                [SurfaceType.ASPHALT.value, SurfaceType.GRAVEL.value, SurfaceType.DIRT.value],
                p=[0.5, 0.3, 0.2],
            )
        elif rc == RoadClass.SERVICE:
            surface = rng.choice(
                [SurfaceType.ASPHALT.value, SurfaceType.GRAVEL.value], p=[0.6, 0.4]
            )
        elif rc == RoadClass.WALKWAY:
            surface = SurfaceType.CONCRETE.value
        elif rc == RoadClass.PARKING_LOT:
            surface = SurfaceType.ASPHALT.value
        elif rc == RoadClass.VEHICULAR_TRAIL:
            surface = SurfaceType.DIRT.value
        else:  # OTHER or null
            surface = SurfaceType.GRAVEL.value

        # One-way directionality by road class
        if rc in (RoadClass.INTERSTATE, RoadClass.US_HIGHWAY):
            one_way = "B"  # divided highways are two-way
        elif rc in (RoadClass.STATE_HIGHWAY, RoadClass.COUNTY):
            one_way = rng.choice(["B", "FT", "TF"], p=[0.8, 0.1, 0.1])
        elif rc == RoadClass.RAMP:
            one_way = "FT"  # ramps are typically one-way
        else:
            one_way = rng.choice(["B", "FT", "TF"], p=[0.9, 0.05, 0.05])

        # Segment type by road class
        if rc == RoadClass.INTERSTATE:
            segment_type = SegmentType.INTERSTATE.value
        elif rc in (RoadClass.US_HIGHWAY, RoadClass.STATE_HIGHWAY):
            segment_type = rng.choice(
                [
                    SegmentType.OTHER_CENTERLINE.value,
                    SegmentType.BRIDGE_OVERPASS.value,
                ],
                p=[0.9, 0.1],
            )
        elif rc == RoadClass.COUNTY:
            segment_type = rng.choice(
                [
                    SegmentType.OTHER_CENTERLINE.value,
                    SegmentType.DRIVEWAY.value,
                ],
                p=[0.95, 0.05],
            )
        else:
            segment_type = SegmentType.OTHER_CENTERLINE.value

        # Route numbers by road class
        fed_route = None
        state_route = None
        county_route = None
        if rc == RoadClass.INTERSTATE:
            fed_route = f"I-{rng.integers(1, 999):02d}"
        elif rc == RoadClass.US_HIGHWAY:
            fed_route = f"US-{rng.integers(1, 999):03d}"
        elif rc == RoadClass.STATE_HIGHWAY:
            state_route = f"SH-{rng.integers(1, 999):03d}"
        elif rc == RoadClass.COUNTY:
            county_route = f"CR-{rng.integers(1, 999):03d}"

        # Municipality left/right (can straddle boundaries)
        muni_left = self.spec.metadata.municipality
        muni_right = self.spec.metadata.municipality
        if rc in (RoadClass.COUNTY, RoadClass.STATE_HIGHWAY) and rng.random() < 0.3:
            muni_right = f"{self.spec.metadata.municipality}_E"

        # Road ownership/maintenance
        if rc in (RoadClass.INTERSTATE, RoadClass.US_HIGHWAY):
            owned_by = "State DOT"
            maint_by = "State DOT"
        elif rc == RoadClass.STATE_HIGHWAY:
            owned_by = "State"
            maint_by = "State"
        elif rc == RoadClass.COUNTY:
            owned_by = "County"
            maint_by = "County"
        else:
            owned_by = "Municipal"
            maint_by = "Municipal"

        # Segment length in meters
        length_m = round(float(geometry.length), 2)

        return {
            "NGUID": make_nguid(self.domain, "rcl", street_id),
            "St_PreMod": name_parts.get("St_PreMod"),
            "St_PreDir": name_parts.get("St_PreDir"),
            "St_PreTyp": name_parts.get("St_PreTyp"),
            "St_PreTypSep": name_parts.get("St_PreTypSep"),
            "St_Name": name_parts["St_Name"],
            "St_PosTyp": name_parts.get("St_PosTyp"),
            "St_PosDir": name_parts.get("St_PosDir"),
            "FULLNAME": name_parts.get("full_name", ""),
            "St_PreDirFull": name_parts.get("St_PreDirFull"),
            "St_PosTypFull": name_parts.get("St_PosTypFull"),
            "St_PosMod": name_parts.get("St_PosMod"),
            "RoadClass": config.road_class.value,
            "Classification": classification,
            "Surface": surface,
            "SegmentType": segment_type,
            "FedRoute": fed_route,
            "StateRoute": state_route,
            "CountyRoute": county_route,
            "MuniLeft": muni_left,
            "MuniRight": muni_right,
            "OwnedBy": owned_by,
            "MaintBy": maint_by,
            "LengthM": length_m,
            "SpeedLimit": config.speed_mph,
            "Lanes": config.lanes,
            "Divided": config.divided,
            "OneWay": one_way,
            "State": self.spec.metadata.state,
            "County": self.spec.metadata.county,
            "Inc_Muni": self.spec.metadata.municipality,
            "DateUpdate": "2026-01-01",
            "DataSource": "SYNTHETIC",
            "Disclaimer": self.spec.metadata.disclaimer,
            "geometry": make_valid(set_precision(geometry, 0.01)),
        }

    def _add_organic_connections(
        self,
        gdf: gpd.GeoDataFrame,
        config: StreetHierarchyLevelConfig,
        rng: np.random.Generator,
    ) -> gpd.GeoDataFrame:
        """Add organic connections using PySGN Watts-Strogatz."""
        # Get intersection nodes
        graph = momepy.gdf_to_nx(gdf, approach="primal")
        nodes = list(graph.nodes())

        if len(nodes) < 4:
            return gdf

        # Create node GeoDataFrame
        node_data = [{"geometry": Point(n), "node_id": i} for i, n in enumerate(nodes)]
        nodes_gdf = gpd.GeoDataFrame(node_data, crs=self.crs)

        # Generate additional connections
        try:
            new_graph = geo_watts_strogatz_network(
                nodes_gdf,
                k=min(3, len(nodes) - 1),
                p=0.2,
                random_state=int(rng.integers(0, 2**31 - 1)),
            )

            # Add new edges as streets. PySGN returns integer node indices
            # into nodes_gdf order, NOT coordinate tuples — map them back
            # through `nodes` (previously LineString([u, v]) drew garbage
            # segments near the origin from raw indices).
            new_lines = []
            for u, v in new_graph.edges():
                u_pt, v_pt = nodes[int(u)], nodes[int(v)]
                if not (graph.has_edge(u_pt, v_pt) or graph.has_edge(v_pt, u_pt)):
                    line = LineString([u_pt, v_pt])
                    if self._far_from_existing(line, gdf, min_dist=30):
                        new_lines.append(
                            self._make_street_record(
                                line, config, f"Arterial Conn {len(new_lines) + 1}", rng
                            )
                        )

            if new_lines:
                import pandas as pd

                gdf = pd.concat([gdf, gpd.GeoDataFrame(new_lines, crs=self.crs)], ignore_index=True)

        except Exception:
            pass  # Skip organic connections on failure

        return gdf

    def _far_from_existing(
        self, line: LineString, existing: gpd.GeoDataFrame, min_dist: float
    ) -> bool:
        """Check if line adds anything beyond the existing streets.

        A new connector's endpoints always TOUCH an existing street, so a
        whole-line distance test rejects every genuine connection. Judge
        duplicates by the line's midpoint instead: a duplicate of an
        existing street has its midpoint on that street, a new diagonal
        does not.
        """
        if len(existing) == 0:
            return True
        midpoint = line.interpolate(0.5, normalized=True)
        tree = existing.sindex
        candidates = list(tree.query(line.buffer(min_dist)))
        return all(midpoint.distance(existing.geometry.iloc[idx]) >= min_dist for idx in candidates)

    def _fallback_collectors(
        self, config: StreetHierarchyLevelConfig, rng: np.random.Generator
    ) -> gpd.GeoDataFrame:
        """Fallback collector generation: simple grid."""
        lines = []
        spacing = config.spacing_m
        width = self.extent.width
        height = self.extent.height

        num_ns = max(1, int(width / spacing))
        num_ew = max(1, int(height / spacing))

        for i in range(num_ns):
            x = self.extent.minx + (i + 0.5) * width / num_ns
            line = LineString([(x, self.extent.miny), (x, self.extent.maxy)])
            lines.append(self._make_street_record(line, config, f"Collector NS {i + 1}", rng))

        for i in range(num_ew):
            y = self.extent.miny + (i + 0.5) * height / num_ew
            line = LineString([(self.extent.minx, y), (self.extent.maxx, y)])
            lines.append(self._make_street_record(line, config, f"Collector EW {i + 1}", rng))

        return gpd.GeoDataFrame(lines, crs=self.crs)
