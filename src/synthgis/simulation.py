"""
Cellular Automata Growth Simulation for SynthGIS.

Simulates town growth over discrete time steps using cellular automata.
Each cell in a grid transitions between states (undeveloped, residential,
commercial, industrial, civic) based on neighbor counts, proximity to
streets, and zoning suitability.

Supports:
- Rule-based cellular automata (Conway-style land use transitions)
- Agent-based growth (developers, households, businesses)
- Integration with TownExpander for physical expansion
- Deterministic seeding via SeedState
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

import geopandas as gpd
import numpy as np
from shapely.geometry import Polygon, box, Point
from shapely.ops import unary_union

from .config import TownSpec
from .seeding import SeedState, make_nguid
from .expansion import TownExpander, ExpansionConfig, ExpansionMode, ExpansionProfile


class CellState(str, Enum):
    """Cellular automata cell states representing land use."""
    UNDEVELOPED = "undeveloped"
    RESIDENTIAL = "residential"
    COMMERCIAL = "commercial"
    INDUSTRIAL = "industrial"
    CIVIC = "civic"


@dataclass(slots=True)
class CAConfig:
    """Configuration for cellular automata growth simulation."""
    grid_size_m: float = 100.0          # Cell size in meters
    steps: int = 10                     # Number of simulation steps
    growth_probability: float = 0.3     # Base probability of development
    min_neighbors: int = 1              # Min developed neighbors to trigger growth
    max_neighbors: int = 8              # Max developed neighbors before overcrowding
    street_proximity_bonus: float = 0.2 # Bonus for cells near streets
    zoning_influence: float = 0.5       # How much zoning affects cell transition
    residential_weight: float = 0.5     # Relative weight for residential growth
    commercial_weight: float = 0.3      # Relative weight for commercial growth
    industrial_weight: float = 0.1      # Relative weight for industrial growth
    civic_weight: float = 0.1           # Relative weight for civic growth


@dataclass(slots=True)
class AgentConfig:
    """Configuration for agent-based growth simulation."""
    num_developers: int = 5             # Number of developer agents
    num_households: int = 50            # Number of household agents
    num_businesses: int = 10            # Number of business agents
    developer_budget: float = 1e6       # Budget per developer
    household_income: float = 60000     # Average household income
    business_capital: float = 500000    # Capital per business
    land_price_base: float = 100        # Base land price per sq m


@dataclass(slots=True)
class SimulationResult:
    """Result of a growth simulation run."""
    success: bool
    steps_completed: int
    final_grid: np.ndarray
    cell_states: list[CellState]
    developed_area_ha: float
    growth_history: list[dict]
    warnings: list[str] = field(default_factory=list)


class GrowthSimulator:
    """
    Cellular automata and agent-based growth simulator.

    Simulates town growth over discrete time steps. Can operate in:
    - CA mode: grid-based land use transitions
    - Agent mode: developer/household/business agents drive growth
    - Hybrid mode: both CA and agents interact
    """

    def __init__(
        self,
        spec: TownSpec,
        seed_state: SeedState,
        config: Optional[CAConfig] = None,
        agent_config: Optional[AgentConfig] = None,
    ):
        """
        Initialize growth simulator.

        Args:
            spec: Town specification
            seed_state: Seed state for reproducible RNG
            config: Cellular automata configuration
            agent_config: Agent-based configuration
        """
        self.spec = spec
        self.seed_state = seed_state
        self.config = config or CAConfig()
        self.agent_config = agent_config or AgentConfig()
        self.rng_ca = seed_state.rng("features.generate")
        self.rng_agents = seed_state.rng("demographics.calibrate")

    def simulate_ca(
        self,
        town_extent: Polygon,
        initial_states: Optional[np.ndarray] = None,
        street_mask: Optional[np.ndarray] = None,
        zoning_mask: Optional[np.ndarray] = None,
    ) -> SimulationResult:
        """
        Run cellular automata growth simulation.

        Args:
            town_extent: Polygon defining the simulation area
            initial_states: Optional initial grid of cell states
            street_mask: Optional boolean grid where True = street present
            zoning_mask: Optional grid of zoning types per cell

        Returns:
            SimulationResult with final grid and growth history
        """
        bounds = town_extent.bounds
        cols = int((bounds[2] - bounds[0]) / self.config.grid_size_m) + 1
        rows = int((bounds[3] - bounds[1]) / self.config.grid_size_m) + 1

        # Initialize grid
        if initial_states is not None:
            grid = initial_states.copy()
        else:
            grid = np.zeros((rows, cols), dtype=int)  # 0 = undeveloped

        # Initialize street and zoning masks
        if street_mask is None:
            street_mask = np.zeros((rows, cols), dtype=bool)
        if zoning_mask is None:
            zoning_mask = np.zeros((rows, cols), dtype=int)

        growth_history = []
        warnings: list[str] = []

        for step in range(self.config.steps):
            new_grid = grid.copy()
            developed_count = 0

            for r in range(rows):
                for c in range(cols):
                    if grid[r, c] != 0:  # Already developed
                        developed_count += 1
                        continue

                    # Count developed neighbors
                    neighbor_count = 0
                    for dr in (-1, 0, 1):
                        for dc in (-1, 0, 1):
                            if dr == 0 and dc == 0:
                                continue
                            nr, nc = r + dr, c + dc
                            if 0 <= nr < rows and 0 <= nc < cols:
                                if grid[nr, nc] != 0:
                                    neighbor_count += 1

                    # Check growth conditions
                    if neighbor_count < self.config.min_neighbors:
                        continue
                    if neighbor_count > self.config.max_neighbors:
                        continue

                    # Base probability
                    prob = self.config.growth_probability

                    # Street proximity bonus
                    if street_mask is not None and street_mask[r, c]:
                        prob += self.config.street_proximity_bonus

                    # Zoning influence
                    zone = zoning_mask[r, c] if zoning_mask is not None else 0
                    zone_weights = [
                        self.config.residential_weight,
                        self.config.commercial_weight,
                        self.config.industrial_weight,
                        self.config.civic_weight,
                    ]
                    if 1 <= zone <= len(zone_weights):
                        prob *= (1.0 + self.config.zoning_influence * zone_weights[zone - 1])

                    # Roll for development
                    if self.rng_ca.random() < prob:
                        # Choose land use type based on weights
                        total_weight = sum(zone_weights)
                        if total_weight > 0:
                            rnd = self.rng_ca.random() * total_weight
                            cumulative = 0.0
                            chosen = 1  # Default residential
                            for i, w in enumerate(zone_weights):
                                cumulative += w
                                if rnd <= cumulative:
                                    chosen = i + 1
                                    break
                            new_grid[r, c] = chosen
                            developed_count += 1

            grid = new_grid
            area_ha = developed_count * (self.config.grid_size_m ** 2) / 10000

            growth_history.append({
                "step": step + 1,
                "developed_cells": int(developed_count),
                "area_ha": float(area_ha),
            })

            # Check for convergence (no new development)
            if developed_count == 0 and step > 0:
                warnings.append(f"Converged at step {step + 1} - no new development")
                break

        # Convert grid to CellState list
        state_map = {
            0: CellState.UNDEVELOPED,
            1: CellState.RESIDENTIAL,
            2: CellState.COMMERCIAL,
            3: CellState.INDUSTRIAL,
            4: CellState.CIVIC,
        }
        cell_states = [state_map.get(int(v), CellState.UNDEVELOPED) for v in grid.flat]

        return SimulationResult(
            success=True,
            steps_completed=len(growth_history),
            final_grid=grid,
            cell_states=cell_states,
            developed_area_ha=float(developed_count * (self.config.grid_size_m ** 2) / 10000),
            growth_history=growth_history,
            warnings=warnings,
        )

    def simulate_agents(
        self,
        town_extent: Polygon,
        existing_buildings: Optional[gpd.GeoDataFrame] = None,
    ) -> SimulationResult:
        """
        Run agent-based growth simulation.

        Agents: developers buy land and build, households consume housing,
        businesses need commercial space.

        Args:
            town_extent: Polygon defining the simulation area
            existing_buildings: Existing building footprints (optional)

        Returns:
            SimulationResult
        """
        bounds = town_extent.bounds
        cols = int((bounds[2] - bounds[0]) / self.config.grid_size_m) + 1
        rows = int((bounds[3] - bounds[1]) / self.config.grid_size_m) + 1

        grid = np.zeros((rows, cols), dtype=int)
        growth_history = []
        warnings: list[str] = []

        # Place existing buildings as developed cells
        if existing_buildings is not None and len(existing_buildings) > 0:
            for _, b in existing_buildings.iterrows():
                centroid = b.geometry.centroid
                r = int((centroid.y - bounds[1]) / self.config.grid_size_m)
                c = int((centroid.x - bounds[0]) / self.config.grid_size_m)
                if 0 <= r < rows and 0 <= c < cols:
                    grid[r, c] = 1  # Residential by default

        # Agent loop
        for step in range(self.config.steps):
            developed_count = int((grid != 0).sum())

            # Developers build on undeveloped cells near existing development
            for _ in range(self.agent_config.num_developers):
                # Find undeveloped cells with developed neighbors
                candidates = []
                for r in range(rows):
                    for c in range(cols):
                        if grid[r, c] != 0:
                            continue
                        # Check neighbors
                        has_neighbor = False
                        for dr in (-1, 0, 1):
                            for dc in (-1, 0, 1):
                                if dr == 0 and dc == 0:
                                    continue
                                nr, nc = r + dr, c + dc
                                if 0 <= nr < rows and 0 <= nc < cols:
                                    if grid[nr, nc] != 0:
                                        has_neighbor = True
                                        break
                            if has_neighbor:
                                break
                        if has_neighbor:
                            candidates.append((r, c))

                if candidates:
                    r, c = candidates[self.rng_agents.integers(len(candidates))]
                    # Developer chooses land use
                    weights = [
                        self.agent_config.residential_weight if hasattr(self.agent_config, 'residential_weight') else 0.5,
                        self.agent_config.commercial_weight if hasattr(self.agent_config, 'commercial_weight') else 0.3,
                        self.agent_config.industrial_weight if hasattr(self.agent_config, 'industrial_weight') else 0.1,
                        self.agent_config.civic_weight if hasattr(self.agent_config, 'civic_weight') else 0.1,
                    ]
                    total = sum(weights)
                    if total > 0:
                        rnd = self.rng_agents.random() * total
                        cumulative = 0.0
                        chosen = 1
                        for i, w in enumerate(weights):
                            cumulative += w
                            if rnd <= cumulative:
                                chosen = i + 1
                                break
                        grid[r, c] = chosen

            area_ha = developed_count * (self.config.grid_size_m ** 2) / 10000
            growth_history.append({
                "step": step + 1,
                "developed_cells": developed_count,
                "area_ha": float(area_ha),
            })

        state_map = {
            0: CellState.UNDEVELOPED,
            1: CellState.RESIDENTIAL,
            2: CellState.COMMERCIAL,
            3: CellState.INDUSTRIAL,
            4: CellState.CIVIC,
        }
        cell_states = [state_map.get(int(v), CellState.UNDEVELOPED) for v in grid.flat]

        return SimulationResult(
            success=True,
            steps_completed=len(growth_history),
            final_grid=grid,
            cell_states=cell_states,
            developed_area_ha=float(developed_count * (self.config.grid_size_m ** 2) / 10000),
            growth_history=growth_history,
            warnings=warnings,
        )

    def grid_to_geodataframe(
        self,
        grid: np.ndarray,
        town_extent: Polygon,
        crs: str = "EPSG:3857",
    ) -> gpd.GeoDataFrame:
        """
        Convert a simulation grid to a GeoDataFrame of cell polygons.

        Args:
            grid: 2D numpy array of cell states
            town_extent: Polygon defining the simulation area bounds
            crs: Coordinate reference system

        Returns:
            GeoDataFrame with one polygon per cell
        """
        bounds = town_extent.bounds
        rows, cols = grid.shape
        cell_w = (bounds[2] - bounds[0]) / cols
        cell_h = (bounds[3] - bounds[1]) / rows

        state_map = {
            0: CellState.UNDEVELOPED,
            1: CellState.RESIDENTIAL,
            2: CellState.COMMERCIAL,
            3: CellState.INDUSTRIAL,
            4: CellState.CIVIC,
        }

        records = []
        for r in range(rows):
            for c in range(cols):
                state = int(grid[r, c])
                if state == 0:
                    continue  # Skip undeveloped cells

                x0 = bounds[0] + c * cell_w
                y0 = bounds[1] + r * cell_h
                x1 = x0 + cell_w
                y1 = y0 + cell_h
                cell_poly = box(x0, y0, x1, y1)

                records.append({
                    "cell_id": f"cell_{r:04d}_{c:04d}",
                    "row": r,
                    "col": c,
                    "land_use": state_map.get(state, CellState.UNDEVELOPED).value,
                    "geometry": cell_poly,
                })

        if not records:
            return gpd.GeoDataFrame(columns=["cell_id", "row", "col", "land_use", "geometry"], crs=crs)

        return gpd.GeoDataFrame(records, crs=crs)