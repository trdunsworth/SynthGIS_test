# SynthGIS Realism Guide

> **How to customize SynthGIS from the command line so synthetic towns
> behave — and look — as much like real places as possible.**

Companion to the [User Guide](USERS_GUIDE.md) (mechanics, CLI, TUI) and
the [README](README.md). This guide explains *what to tune, how far, and
what actually responds*, lever by lever, then gives copy-paste archetype
recipes for common place types.

**Contents**

1. [First, understand the generator](#1-first-understand-the-generator)
2. [Rule #1: CRS units are your spacing units](#2-rule-1-crs-units-are-your-spacing-units)
3. [Streets: spacing, speed, class, lanes](#3-streets-spacing-speed-class-lanes)
4. [Zoning & parcels: where things go](#4-zoning--parcels-where-things-go)
5. [Buildings & addresses: the visible tells](#5-buildings--addresses-the-visible-tells)
6. [Operational realism: stations, zones, schools](#6-operational-realism-stations-zones-schools)
7. [Seeds: variation without chaos](#7-seeds-variation-without-chaos)
8. [Archetype recipes](#8-archetype-recipes)
9. [Terrain, DEMs and 3D](#9-terrain-dems-and-3d)
10. [The realism loop: measure, compare, adjust](#10-the-realism-loop-measure-compare-adjust)
11. [Command-line-only tuning (no YAML edits)](#11-command-line-only-tuning-no-yaml-edits)
12. [Honest ceilings](#12-honest-ceilings)

---

## 1. First, understand the generator

Realism advice only helps if you know which knobs are real. SynthGIS
builds a town in stages (User Guide §8); the parts that most affect
*perceived* realism are:

| Stage | What actually happens | Visible consequence |
|---|---|---|
| Arterials | Perturbed orthogonal grid (jitter ±10% of spacing) + a few organic PySGN/Watts–Strogatz diagonals | Mostly-grid city with occasional diagonal avenues — very "Midwestern grid + one Broadway" |
| Collectors | PySGN Watts–Strogatz (k≈4, rewiring p=0.3) between arterial junctions | Irregular mid-level mesh, some shortcuts |
| Locals | Each block cut by streets parallel to its long axis at `local.spacing_m` | Subdivisions look gridded; block interiors get filled at your spacing |
| Zoning | Blocks within 200 m of an arterial: 70% commercial; civic rare/random; rest by your proportions *(hardcoded corridor rule)* | Ribbon commercial along arterials — tune via arterial density + proportions |
| Parcels | Recursive subdivision to your zone min/max parcel areas | Parcel grain follows your numbers |
| Buildings | Footprint = parcel inset by setback, scaled to coverage; floors random in your `[min,max]` | Roofline/floor realism comes from `floors` + `coverage` |
| Stations | Sampled along arterials inside each service boundary | Stations hug arterials like real ones |
| Zones | Voronoi around stations, clipped to service boundaries | Plausible response areas |

Everything randomized flows from per-module seed substreams — changing
one knob (or the seed) re-rolls only downstream randomness cleanly.

---

## 2. Rule #1: CRS units are your spacing units

**This is the single biggest realism footgun.** The generator computes
street counts as `extent_width / spacing_m` *in projected-CRS units* —
it does not convert metres for you.

The shipped example pairs EPSG:2263 (**US survey feet**) with
`spacing_m: 800`. The extent is 150 000 ft wide, so the arterial grid
comes out at ~187 lines per direction spaced 800 **feet** (≈244 m)
apart — a hyper-dense waffle, however "800 m" reads in the YAML.

Fix, either way:

- **Prefer a metre CRS** (UTM `EPSG:326xx` for your longitude, or
  `EPSG:3857` for throwaway work) and metre extents. Then
  `spacing_m: 800` means 800 m.
- **Or keep a feet CRS and convert**: spacing_ft = spacing_m × 3.28084.
  800 m → 2625 ft; 300 m → 984 ft; 100 m → 328 ft. Parcel areas remain
  in m² in the schema — note those are *also* interpreted in CRS² units
  by the geometry code, so a feet CRS inflates parcel-vs-extent ratios
  the other way. Consistency is achievable, but metres end-to-end is
  far less error-prone.

Quick sanity check before any long run: estimate arterial count ≈
extent_width/spacing + extent_height/spacing. If that number surprises
you, stop and fix units *now* — it's a 10-second calculation vs. a
10-minute regeneration.

---

## 3. Streets: spacing, speed, class, lanes

In `street_hierarchy.{arterial,collector,local,cul_de_sac}`:

- **`spacing_m` is the lever; `target_length_km` is advisory.**
  Generation lays streets out by spacing (User Guide §7). Set
  `target_length_km` for documentation, ignore it for density.
- **Density math.** Streets of one level ≈ (W+H)/spacing lines;
  total network length grows roughly inversely with spacing. Halving
  local spacing ≈ doubles local streets *and* roughly quadruples
  parcels/buildings downstream — generation time follows. Grow towns
  by extent first, density second.
- **Typical real-world spacings (metres):** arterials 800–2000 m in
  cities, 2000–5000 m+ rural; collectors 300–800 m; locals 80–150 m
  urban/suburban blocks, 150–300 m rural. Cul-de-sac spacing ~50 m
  (placement inside blocks is simplified — see §12).
- **`speed_mph` + `road_class` shape behavior, not just labels.**
  Speeds feed routing travel-times (`length / speed`), so a town whose
  arterials are 25 mph routes like one. Defaults that read true:
  arterial SH/US 40–55, collector CO 30–40, local LO 25, cul-de-sac 15.
  Use `I`/`RA` sparingly (interstate/ramp semantics) unless modeling a
  highway corridor.
- **Hierarchy sanity:** spacings should strictly decrease
  arterial > collector > local (e.g. 1000 / 400 / 120). Equal spacings
  produce competing grids and muddy block shapes; inverted spacings
  produce nonsense blocks.
- **Aspect ratio matters.** A 4:1 extent makes long E–W arterials and
  the local cutter follow the long axis — good for valley/ridge towns,
  bad for compact downtowns. Square-ish extents read as grid towns;
  2:1 reads as a corridor town.

---

## 4. Zoning & parcels: where things go

Proportions must sum to 1.0 — but *placement* is only partly yours:

- **Commercial follows arterials automatically** (200 m corridor,
  70% hit rate — hardcoded in `parcels/zoning.py`). To get a real
  downtown instead of ribbons, raise arterial density near the centre
  indirectly via extent/spacing… or accept ribbons (many real towns
  *are* ribbon commercial along the highway — often the most faithful
  option).
- **Industrial is proportion-random** outside corridors: expect
  scattered industrial blocks unless you cluster via small extent +
  high local arterial density. For a believable industrial corridor,
  raise arterial share (few, wide-spaced arterials) + industrial
  proportion, and accept some scatter.
- **Civic is rare-by-design** (proportion × 0.1 random gate). To
  guarantee civic presence (courthouse square, school/civic campus),
  bump `civic.proportion` above its "share" intuition — e.g. 0.15–0.25
  in the YAML to land ~5% on the ground. Verify with the Inspect view
  (TUI action 3) rather than trusting the YAML number.
- **Parcel sizes are the grain of the town.** Residential 400–2000 m²
  ≈ suburban lots; 150–600 m² ≈ urban rowhouses; industrial
  5000–50000 m² warehouse superlots. Tight min/max ratios → uniform
  subdivisions (new suburbs); wide ratios → organic mixed grain (older
  towns). `setback_m` and `building_coverage` then decide how much of
  each parcel the building may claim — large setbacks + low coverage
  read as exurban; small setbacks + 0.5–0.7 coverage read urban.

---

## 5. Buildings & addresses: the visible tells

- **Floors drive skyline.** Residential `[1,2]` everywhere reads
  flat-suburban; commercial `[1,3]` caps your downtown at walk-up
  height. For a taller core, raise commercial/civic floors — but know
  every floor also multiplies address points and 3D volume downstream.
- **Building-type mix is configurable** (`building_type_weights` per
  zone). Without it, types are uniform 25/25/25/25 — which silently
  makes a quarter of your "houses" apartments and inflates population
  (see demographics). Single-family suburb:
  `{house: 6, townhouse: 2, duplex: 1, apartment: 1}`; dense core:
  the reverse. Tune this *before* trusting any population number.
- **Mixed-use buildings** (`mixed_use: {enabled, share, …}`) convert a
  share of commercial buildings to retail-at-grade + apartments above
  (`building_type=mixed_use`): storefronts with residents over them is
  the single strongest downtown tell, and both populations count the
  right floors. Downtown cores: `share: 0.5–0.8`; strip suburbs: 0.
- **Named features** (`features:`) plant a university, industrial
  park, corporate/business/research campus, hospital campus or
  shopping center on whole blocks — the fastest way to make a town
  read as a *place* instead of a grid. Give a university
  `students:` (dormitories count beds as residents: 20/floor) and a
  campus `employees:` for daytime realism. For a county seat, use
  `type: county_seat` — courthouse, county administration and sheriff's
  office are guaranteed anchors, with jail, EOC/911, clerk/recorder,
  DMV, public works, records archive, health/social services and a
  parking garage drawn from the weighted pool; pair it with
  `operational.psap_count` and station counts for the service side.
- **Generate to a population** (`population.target` or
  `--population-target N`): the extent is dry-run-scaled, then
  buildings are calibrated (floors trimmed/added, types upgraded/
  downgraded) to land within tolerance. Prefer fixing the mix first
  (weights above) and letting the target adjust floors — a target met
  purely by downgrading every apartment reads as an empty town.
- **3D (flag `--3d`, §9):** roofs default by zone (residential gabled,
  commercial/industrial flat, civic hipped≈flat), floor height jittered
  ±0.2 m, ~10% of buildings get a random roof swap. That 10% "wrong
  roof" is a feature for streetscape variety — and a tell if you zoom in.
- **Street names** come from curated fictional pools in
  `streets/naming.py` (trees/geography/presidents for arterials,
  courts/loops for locals in the hierarchical generator). They are
  **not YAML-configurable** — to rename a town's streets, edit those
  pools (developer path, see `EXTENDING.md` §Naming).
- **Address ranges are real but sequential**: centerlines carry
  per-street `FromAddr_*`/`ToAddr_*` ranges assigned in street order
  honoring `addressing.parity` (`even_odd`/`all_even`/`all_odd`) and
  `base_interval`, and SSAP house numbers are drawn from the nearest
  centerline's range. Tuning `base_interval` now visibly changes
  numbering density — but numbers don't follow true geodetic
  distance-from-origin, so treat exact values as plausible, not
  surveyed.

---

## 6. Operational realism: stations, zones, schools

- **Station counts should scale with area + extent.** Rule of thumb:
  fire/EMS stations every ~4–9 km² urban (closer downtown), police
  fewer. On a 2×2 km test town, 1 of each is right; on 100 km², use
  the schema maxima sensibly (fire 6–10, police 3–6, EMS 4–8) rather
  than the caps blindly. Stations are placed along arterials — sparse
  arterials ⇒ clustered stations; check with a-station-spacing
  eyeball in QGIS.
- **`psap_count`** splits the PSAP boundary (Voronoi); 1 for small
  towns, 2–3 for county-scale extents. More PSAPs ⇒ more boundary
  complexity for LoST testing.
- **`response_zones_per_service`** subdivides each service area;
  zones are Voronoi around stations, so zone count should never
  exceed station count by much — 1 zone per station reads truest.
- **Schools** (`operational.schools`): `count_per_zone` ×
  `min/max_students` shape the `SchoolPolygon` layer (placement uses
  fire zones as context). Exurban towns: huge parcels, 200–800
  students; urban: more, smaller. Verify counts via Inspect — the
  generator caps schools at roughly half the zone count.

---

## 7. Seeds: variation without chaos

- **Sweep seeds to find a "good" town, then lock it.** Because each
  stage has its own substream, seed 7 → 8 gives a sibling town with
  the same *character* (same spec) but different layout details —
  ideal for generating a small ensemble for training/testing.
- **One lever at a time.** Change spacing *or* proportions *or* seed,
  regenerate, compare counts (§10). Changing three things guarantees
  you learn nothing about which one fixed the waffle-grid problem.
- **Record the seed with the artifact.** Generation prints the master
  seed and stores it (+ substreams) in the `metadata` layer — cite
  that in filenames (`town_s42.gpkg`) and any downstream bug reports.
- **A seed is not a realism knob.** No seed makes a feet-CRS town less
  waffly. If every seed looks wrong the same way, the spec is wrong.

---

## 8. Archetype recipes

All recipes assume a **metre CRS** (`EPSG:3857` below; prefer UTM for
serious metric fidelity). Copy `config/town_spec.yaml`, then override
the blocks shown. Proportions must sum to 1.0.

### 8a. Rural village (highway crossroads)

```yaml
crs: {projected: "EPSG:3857", geographic: "EPSG:4326"}
extent: {minx: 0, maxx: 4000, miny: 0, maxy: 3000}     # 12 km²
seed: 42
street_hierarchy:
  arterial:  {spacing_m: 2500, road_class: "SH", speed_mph: 55, lanes: 2}
  collector: {spacing_m: 1200, road_class: "CO", speed_mph: 35, lanes: 2}
  local:     {spacing_m: 300,  road_class: "LO", speed_mph: 25, lanes: 2}
zoning:
  residential: {proportion: 0.70, min_parcel_sqm: 1500, max_parcel_sqm: 8000,  setback_m: 12, building_coverage: 0.20, floors: [1, 1]}
  commercial:  {proportion: 0.15, min_parcel_sqm: 2000, max_parcel_sqm: 15000, setback_m: 15, building_coverage: 0.30, floors: [1, 2]}
  industrial:  {proportion: 0.10, min_parcel_sqm: 10000, max_parcel_sqm: 60000, setback_m: 20, building_coverage: 0.40, floors: [1, 1]}
  civic:       {proportion: 0.05, min_parcel_sqm: 3000, max_parcel_sqm: 20000, setback_m: 15, building_coverage: 0.30, floors: [1, 2]}
operational: {psap_count: 1, fire_stations: 1, police_stations: 1, ems_stations: 1, hospitals: 1, response_zones_per_service: 1}
```

*Reads as:* one highway pair crossing, sparse locals, big lots, single
everything. Watch-out: commercial will ribbon along the SH arterials —
exactly right for a crossroads village.

### 8b. Suburban subdivision town

```yaml
extent: {minx: 0, maxx: 6000, miny: 0, maxy: 5000}     # 30 km²
street_hierarchy:
  arterial:  {spacing_m: 1500, road_class: "SH", speed_mph: 45, lanes: 4, divided: true}
  collector: {spacing_m: 600,  road_class: "CO", speed_mph: 35, lanes: 2}
  local:     {spacing_m: 120,  road_class: "LO", speed_mph: 25, lanes: 2}
zoning:
  residential: {proportion: 0.80, min_parcel_sqm: 500, max_parcel_sqm: 1800, setback_m: 6,  building_coverage: 0.35, floors: [1, 2]}
  commercial:  {proportion: 0.10, min_parcel_sqm: 1500, max_parcel_sqm: 12000, setback_m: 12, building_coverage: 0.45, floors: [1, 3]}
  industrial:  {proportion: 0.05, min_parcel_sqm: 8000, max_parcel_sqm: 40000, setback_m: 18, building_coverage: 0.55, floors: [1, 2]}
  civic:       {proportion: 0.05, min_parcel_sqm: 2000, max_parcel_sqm: 15000, setback_m: 10, building_coverage: 0.40, floors: [1, 3]}
operational: {psap_count: 1, fire_stations: 3, police_stations: 2, ems_stations: 2, hospitals: 1, response_zones_per_service: 3}
```

*Reads as:* tight local grid (120 m blocks), arterial boulevards with
ribbon retail, schools anchoring subdivisions. Generation is heavier —
expect minutes, not seconds.

### 8c. Dense small-city grid

```yaml
extent: {minx: 0, maxx: 3000, miny: 0, maxy: 3000}     # 9 km² core
street_hierarchy:
  arterial:  {spacing_m: 800, road_class: "US", speed_mph: 35, lanes: 4, divided: true}
  collector: {spacing_m: 300, road_class: "CO", speed_mph: 30, lanes: 2}
  local:     {spacing_m: 90,  road_class: "LO", speed_mph: 25, lanes: 2}
zoning:
  residential: {proportion: 0.50, min_parcel_sqm: 200, max_parcel_sqm: 900,   setback_m: 3,  building_coverage: 0.55, floors: [2, 4]}
  commercial:  {proportion: 0.30, min_parcel_sqm: 800, max_parcel_sqm: 8000,  setback_m: 5,  building_coverage: 0.65, floors: [2, 5]}
  industrial:  {proportion: 0.10, min_parcel_sqm: 3000, max_parcel_sqm: 20000, setback_m: 8,  building_coverage: 0.60, floors: [1, 2]}
  civic:       {proportion: 0.10, min_parcel_sqm: 1500, max_parcel_sqm: 12000, setback_m: 6,  building_coverage: 0.50, floors: [2, 4]}
operational: {psap_count: 1, fire_stations: 4, police_stations: 3, ems_stations: 3, hospitals: 2, response_zones_per_service: 4}
```

*Reads as:* fine grain, taller core, commercial along every arterial
(everything is within 200 m of one). Validate carefully — dense
extents stress topology checks.

### 8d. Industrial / logistics corridor town

```yaml
extent: {minx: 0, maxx: 8000, miny: 0, maxy: 2500}     # long E–W strip 20 km²
street_hierarchy:
  arterial:  {spacing_m: 3000, road_class: "SH", speed_mph: 55, lanes: 4}
  collector: {spacing_m: 900,  road_class: "CO", speed_mph: 40, lanes: 2}
  local:     {spacing_m: 250,  road_class: "LO", speed_mph: 25, lanes: 2}
zoning:
  residential: {proportion: 0.45, min_parcel_sqm: 800,  max_parcel_sqm: 3000,  setback_m: 8,  building_coverage: 0.30, floors: [1, 2]}
  commercial:  {proportion: 0.15, min_parcel_sqm: 2000, max_parcel_sqm: 15000, setback_m: 15, building_coverage: 0.40, floors: [1, 2]}
  industrial:  {proportion: 0.35, min_parcel_sqm: 10000, max_parcel_sqm: 80000, setback_m: 25, building_coverage: 0.65, floors: [1, 2]}
  civic:       {proportion: 0.05, min_parcel_sqm: 2000, max_parcel_sqm: 12000, setback_m: 10, building_coverage: 0.35, floors: [1, 3]}
operational: {psap_count: 1, fire_stations: 2, police_stations: 2, ems_stations: 1, hospitals: 1, response_zones_per_service: 2}
```

*Reads as:* sparse arterials, superlot warehouses, housing pushed to
the edges. Industrial scatter is the known tell (§4) — small counts
of industrial blocks read fine; if scatter dominates, shrink the
extent so "random" becomes "clustered by scarcity".

### 8e. Large spread-out city (stress test)

```yaml
extent: {minx: 0, maxx: 15000, miny: 0, maxy: 12000}   # 180 km²
street_hierarchy:
  arterial:  {spacing_m: 1800, road_class: "SH", speed_mph: 50, lanes: 4, divided: true}
  collector: {spacing_m: 700,  road_class: "CO", speed_mph: 40, lanes: 2}
  local:     {spacing_m: 150,  road_class: "LO", speed_mph: 25, lanes: 2}
operational: {psap_count: 3, fire_stations: 8, police_stations: 6, ems_stations: 6, hospitals: 3, response_zones_per_service: 6}
```

*Reads as:* arterial mesh + suburban infill at scale. Budget real
time/memory; validate in pieces (inspect counts per layer before
trusting routing).

---

## 9. Terrain, DEMs and 3D

CLI reality today (User Guide §14): `generate --dem dem.tif` (or
`terrain.dem_path` in the spec) flags over-grade streets and samples
parcel ground elevation; `terrain:`/`buildings_3d:` YAML blocks are
wired (see User Guide §7). The DEM still doesn't re-route streets
around slopes — grades are flagged, not avoided.

```bash
# 1) Generate 2D, then add DEM-sampled ground elevation + 3D buildings
synthgis buildings-3d output/town.gpkg -o output/town_3d.gpkg --dem data/dem.tif
# (constants/roofs follow --config or buildings_3d: in the spec)

# 2) Or generate Z-enabled buildings in one pass
synthgis generate -c spec.yaml -o town.gpkg --3d --dem data/dem.tif
```

From Python, `synthgis.terrain.TerrainModel` loads a GeoTIFF
(rioxarray/rasterstats), derives slope/aspect, computes zonal
elevation stats per parcel/zone, and flags streets exceeding a
`max_grade_pct` (`constrain_streets`) — use those flags to *reject or
re-space* implausible hillside grids in your own loop rather than
expecting the generator to contour streets around slopes for you.

Realism tips: DEMs at 10–30 m posting with `max_grade_pct` 6–10%
(8% default in examples) keep streets plausible; pair buildings-3d
with `--dem` whenever the town sits on relief — flat-roofed boxes
floating at z=0 on a hillside DEM is the fastest way to look fake in
QGIS 3D view. Roof realism: residential gabled, commercial/industrial
flat, civic hipped (currently flat-fallback geometry with hipped
height bookkeeping) — see `buildings/building_3d.py`. The `buildings-3d`
command takes `--config`/`--seed`; by default it uses the repo-root
`config/town_spec.yaml` and the `master_seed` recorded in the
GeoPackage metadata, and honors `buildings_3d.roof_type_by_zone`.

---

## 10. The realism loop: measure, compare, adjust

Never tune blind. After each generation:

```bash
synthgis validate output/town.gpkg --config spec.yaml     # errors? fix first
python tui.py   # → 3 Inspect: layer counts at a glance
```

Then quantitative checks (Python/geopandas):

- **Road km by class** vs. your spacing intent:
  `roads.groupby("RoadClass").geometry.length.sum()` (convert CRS
  units if feet!). Arterial share of network length ~10–20% reads
  typical; 60%+ means your "arterials" *are* the grid (units bug, §2).
- **Parcels/buildings per km²** vs. archetype (§8): a suburb at
  120 m local spacing should land in the low hundreds of parcels/km²;
  thousands ⇒ spacing/units error.
- **Station spacing:** nearest-station distances from a sample of
  address points; median drive-time to first-due station should feel
  like your archetype (routing service `/nearest` does this live).
- **Morphology:** Moran's I / LISA / Getis-Ord on parcel areas or
  building heights (`synthgis.validation.morphology.validate_morphology`)
  vs. a real-city benchmark — clustered (high I) vs. random (I≈0)
  tells you whether zoning grain reads organic or synthetic.
- **Eyeball in QGIS** styled by `RoadClass`/`zone_type`: ribbons on
  arterials? cul-de-sac behaviour? corridor vs. scatter industrial?
  The map catches what counts miss.

Adjust **one lever**, regenerate (same seed for comparability, new
seed to confirm it's not a fluke), and repeat.

---

## 11. Command-line-only tuning (no YAML edits)

Only a handful of things are CLI-tunable without touching the spec —
everything structural needs a YAML copy:

```bash
cp config/town_spec.yaml my_town.yaml   # then edit my_town.yaml
```

| CLI lever | Effect |
|---|---|
| `--seed N` (`generate`) | New sibling town, same character — the cheapest realism A/B test |
| `--3d / --2d` | Z-enabled buildings on/off |
| `--validate / --no-validate` | Skip checks for fast iterations (validate before publishing!) |
| `--export-graph`, `--pgrouting` | Routing artifacts for service testing |
| TUI (`python tui.py` → 1) | Same options via wizard prompts, with command preview |

Programmatic spec tweaks without a text editor (`spec.to_yaml()`
round-trips through the loader):

```python
from synthgis.config import load_town_spec

spec = load_town_spec("config/town_spec.yaml")
spec.seed = 1234
spec.street_hierarchy.local.spacing_m = 180
spec.zoning.residential.proportion = 0.60
spec.zoning.commercial.proportion = 0.25   # keep the four summing to 1.0!
spec.to_yaml("spec_1234.yaml")
```

---

## 12. Honest ceilings

What no YAML tuning can fix yet — plan around these:

- **Grid + jitter is the arterial character.** True organic street
  growth (radials, contour-following, historic cores) needs code
  changes in `streets/generator.py`, not config. PySGN organic
  connections soften the grid; they don't replace it.
- **Commercial/industrial placement rules are simplified** (§4):
  corridor ribbons and proportion-scatter, no downtown gravity model.
- **Cul-de-sac placement is simplified** inside blocks; `spacing_m`
  for `cul_de_sac` is intent, largely decorative today.
- **Address numbering is sequential** (§5), not distance-based
  geocoding — plausible values, not true ranges from an origin.
- **`target_length_km` doesn't drive layout** (§3); spacings rule.
- **Terrain doesn't bend streets** in `generate` (§9): over-grade
  segments are flagged via `--dem`, not avoided.
- **Street-name pools are code, not config** (§5).

Within those ceilings, the levers above are genuinely effective: units
discipline (§2), spacings (§3), zoning grain (§4), seed ensembles (§7),
and the measure-compare loop (§10) take a town from "obviously
synthetic waffle" to "plausible place that happens to be fictional" —
which is exactly what NG9-1-1 testing, training, and SynthCCD
simulation need.

---

*See also: [User Guide](USERS_GUIDE.md) §7 (config reference), §10
(validation), §14 (known limitations); [README](README.md) (layers &
references); [`EXTENDING.md`](EXTENDING.md) (changing the generator
itself).*
