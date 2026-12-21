"""
SynthGIS terminal user interface (TUI).

An interactive, menu-driven front end to the ``synthgis`` command line
interface, built on Rich (already a core dependency — no extra packages
required). Every action either:

* runs the equivalent ``synthgis`` CLI command in a subprocess
  (``python -m synthgis.cli ...``), so long-running or blocking commands
  (services) never trap the TUI, output streams live to the terminal, and
  the exact command line is shown before anything executes; or
* reads a GeoPackage directly (Inspect) with pyogrio/geopandas.

Launch it any of these ways::

    python tui.py                 # repo root shim
    python -m synthgis.tui        # module form
    synthgis-tui                  # console script (after `pip install -e .`)

Non-interactive checks (handy in scripts/CI)::

    python -m synthgis.tui --version
    python -m synthgis.tui --check
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table

from . import __version__

console = Console()

DEFAULT_CONFIG = "config/town_spec.yaml"
DEFAULT_OUTPUT = "output/synthetic_town.gpkg"
DEFAULT_GRAPH = "output/routing_graph.pkl"
DEFAULT_ROUTING_PORT = 8000
DEFAULT_LOST_PORT = 8001


# ─── Command builders (pure functions — unit-testable without a TTY) ────────

def cli_argv(*args: str | Path) -> list[str]:
    """Argv prefix that invokes the SynthGIS CLI in a fresh interpreter."""
    return [sys.executable, "-m", "synthgis.cli", *[str(a) for a in args]]


def build_generate_argv(
    config: str | Path,
    output: str | Path,
    *,
    seed: int | None = None,
    buildings_3d: bool = False,
    validate: bool = True,
    postgis: str | None = None,
    qc: bool = False,
    pgrouting: str | Path | None = None,
    export_graph: str | Path | None = None,
) -> list[str]:
    """Argv for ``synthgis generate`` reflecting only the requested options."""
    argv = cli_argv("generate", "--config", config, "--output", output)
    if seed is not None:
        argv += ["--seed", str(seed)]
    if buildings_3d:
        argv.append("--3d")
    argv.append("--validate" if validate else "--no-validate")
    if pgrouting:
        argv += ["--pgrouting", pgrouting]
    if export_graph:
        argv += ["--export-graph", export_graph]
    if postgis:
        argv += ["--postgis", postgis]
        if qc:
            argv.append("--qc")
    return argv


def build_validate_argv(
    gpkg: str | Path,
    *,
    config: str | Path | None = None,
    postgis: str | None = None,
) -> list[str]:
    """Argv for ``synthgis validate``."""
    argv = cli_argv("validate", gpkg)
    if config:
        argv += ["--config", config]
    if postgis:
        argv += ["--postgis", postgis]
    return argv


def build_export_graph_argv(gpkg: str | Path, output: str | Path) -> list[str]:
    """Argv for ``synthgis export-graph``."""
    return cli_argv("export-graph", gpkg, "--output", output)


def build_buildings_3d_argv(
    gpkg: str | Path,
    output: str | Path,
    *,
    dem: str | Path | None = None,
) -> list[str]:
    """Argv for ``synthgis buildings-3d``."""
    argv = cli_argv("buildings-3d", gpkg, "--output", output)
    if dem:
        argv += ["--dem", dem]
    return argv


def build_serve_routing_argv(
    gpkg: str | Path,
    *,
    host: str = "0.0.0.0",
    port: int = DEFAULT_ROUTING_PORT,
    graph_pickle: str | Path | None = None,
) -> list[str]:
    """Argv for ``synthgis serve-routing``."""
    argv = cli_argv("serve-routing", gpkg, "--host", host, "--port", str(port))
    if graph_pickle:
        argv += ["--graph-pickle", graph_pickle]
    return argv


def build_serve_lost_argv(
    gpkg: str | Path,
    *,
    host: str = "0.0.0.0",
    port: int = DEFAULT_LOST_PORT,
) -> list[str]:
    """Argv for ``synthgis serve-lost``."""
    return cli_argv("serve-lost", gpkg, "--host", host, "--port", str(port))


def preview_command(argv: Sequence[str]) -> str:
    """Shell-quoted one-line rendering of an argv, for display/confirmation."""
    return shlex.join([str(a) for a in argv])


# ─── Execution helpers ───────────────────────────────────────────────────────

def run_command(argv: Sequence[str]) -> int:
    """Run *argv* (never through a shell), streaming output to the terminal.

    Returns the child exit code; 130 if the user interrupts with Ctrl+C.
    """
    console.print(f"\n[bold]Running:[/bold] {preview_command(argv)}\n")
    try:
        completed = subprocess.run([str(a) for a in argv], check=False)
        return completed.returncode
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/yellow]")
        return 130


def confirm_overwrite(path: str | Path) -> bool:
    """True if *path* does not exist, or the user confirms replacing it."""
    if Path(path).exists():
        return Confirm.ask(f"[yellow]{path} exists. Overwrite?[/yellow]", default=False)
    return True


def inspect_geopackage(gpkg: str | Path) -> list[tuple[str, int]]:
    """Return ``(layer, feature_count)`` rows for every layer in *gpkg*.

    Raises FileNotFoundError for a missing file and propagates pyogrio /
    geopandas errors for unreadable ones — callers decide how to present them.
    """
    import geopandas as gpd
    import pyogrio

    path = Path(gpkg)
    if not path.exists():
        raise FileNotFoundError(f"No such file: {path}")
    rows: list[tuple[str, int]] = []
    for layer_row in pyogrio.list_layers(path):
        layer_name = str(layer_row[0])
        try:
            rows.append((layer_name, len(gpd.read_file(path, layer=layer_name))))
        except Exception:  # non-spatial or unreadable layer — report as ?
            rows.append((layer_name, -1))
    return rows


# ─── Interactive actions ─────────────────────────────────────────────────────

def _ask_path(prompt: str, default: str) -> str:
    """Prompt the user for a file path.

    Args:
        prompt: The prompt text to display.
        default: The default value if the user enters nothing.

    Returns:
        The user-entered path string (stripped).
    """
    return Prompt.ask(prompt, default=default).strip()


def _ask_optional(prompt: str) -> str | None:
    """Prompt the user for an optional value.

    Args:
        prompt: The prompt text to display.

    Returns:
        The user-entered value, or None if blank.
    """
    value = Prompt.ask(f"{prompt} (blank = skip)", default="").strip()
    return value or None


def action_generate() -> int:
    """Run the generate command interactively.

    Prompts the user for config path, output path, seed, 3D buildings,
    validation, graph export, pgRouting export, and PostGIS connection,
    then builds and runs the generate command.

    Returns:
        Exit code from run_command (0 on success).
    """
    config = _ask_path("Town spec YAML", DEFAULT_CONFIG)
    if not Path(config).exists():
        console.print(f"[yellow]Warning: {config} not found.[/yellow]")
        if not Confirm.ask("Continue anyway?", default=False):
            return 0
    output = _ask_path("Output GeoPackage", DEFAULT_OUTPUT)
    if not confirm_overwrite(output):
        return 0

    seed_text = Prompt.ask("Seed override (blank = use config)", default="").strip()
    seed = int(seed_text) if seed_text else None
    buildings_3d = Confirm.ask("Generate 3D buildings (--3d)?", default=False)
    validate = Confirm.ask("Run validation after generation?", default=True)
    export_graph = _ask_optional("Export routing graph pickle to")
    pgrouting = _ask_optional("Export pgRouting SQL to")
    postgis = _ask_optional("PostGIS connection URL")
    qc = Confirm.ask("Run NENA QC checks (requires PostGIS)?", default=False) if postgis else False

    argv = build_generate_argv(
        config,
        output,
        seed=seed,
        buildings_3d=buildings_3d,
        validate=validate,
        postgis=postgis,
        qc=qc,
        pgrouting=pgrouting,
        export_graph=export_graph,
    )
    console.print(Panel(preview_command(argv), title="Command preview", expand=False))
    if not Confirm.ask("Run it?", default=True):
        return 0
    return run_command(argv)


def action_validate() -> int:
    """Run the validate command interactively.

    Prompts for a GeoPackage path, optional config YAML, and optional
    PostGIS URL for QC checks.

    Returns:
        Exit code from run_command (0 on success).
    """
    gpkg = _ask_path("GeoPackage to validate", DEFAULT_OUTPUT)
    config = _ask_optional("Town spec YAML for reference")
    postgis = _ask_optional("PostGIS connection URL for QC checks")
    return run_command(build_validate_argv(gpkg, config=config, postgis=postgis))


def action_inspect() -> int:
    """Inspect a GeoPackage and print layer/feature counts.

    Prompts for a GeoPackage path, reads all layers with pyogrio,
    and displays a table of layer names and feature counts.

    Returns:
        Exit code (0 on success, 1 on failure).
    """
    gpkg = _ask_path("GeoPackage to inspect", DEFAULT_OUTPUT)
    try:
        rows = inspect_geopackage(gpkg)
    except (FileNotFoundError, Exception) as exc:  # noqa: BLE001 - show any read failure
        console.print(f"[red]Could not inspect {gpkg}: {exc}[/red]")
        return 1
    table = Table(title=f"Layers in {gpkg}")
    table.add_column("Layer", style="cyan")
    table.add_column("Features", justify="right", style="green")
    for name, count in rows:
        table.add_row(name, "?" if count < 0 else str(count))
    console.print(table)
    console.print(f"[dim]Total: {sum(c for _, c in rows if c >= 0)} features "
                  f"across {len(rows)} layers (including metadata).[/dim]")
    return 0


def action_export_graph() -> int:
    """Export the routing graph from a GeoPackage to a pickle file.

    Prompts for the input GeoPackage and output pickle path.

    Returns:
        Exit code from run_command (0 on success).
    """
    gpkg = _ask_path("GeoPackage with street network", DEFAULT_OUTPUT)
    output = _ask_path("Routing graph pickle", DEFAULT_GRAPH)
    if not confirm_overwrite(output):
        return 0
    return run_command(build_export_graph_argv(gpkg, output))


def action_buildings_3d() -> int:
    """Convert 2D building footprints to Z-enabled 3D buildings.

    Prompts for input GeoPackage, output path, and optional DEM raster.

    Returns:
        Exit code from run_command (0 on success).
    """
    gpkg = _ask_path("Input GeoPackage (2D buildings)", DEFAULT_OUTPUT)
    output = _ask_path("Output GeoPackage (3D buildings)", "output/synthetic_town_3d.gpkg")
    if not confirm_overwrite(output):
        return 0
    dem = _ask_optional("DEM raster for ground elevation")
    return run_command(build_buildings_3d_argv(gpkg, output, dem=dem))


def action_serve_routing() -> int:
    """Start the FastAPI routing service interactively.

    Prompts for GeoPackage path, host, port, and optional graph pickle,
    then runs the routing service (blocking until Ctrl+C).

    Returns:
        Exit code from run_command (0 on success).
    """
    gpkg = _ask_path("GeoPackage with street network", DEFAULT_OUTPUT)
    host = _ask_path("Host", "0.0.0.0")
    port_text = Prompt.ask("Port", default=str(DEFAULT_ROUTING_PORT)).strip()
    pickle_path = _ask_optional("Pre-exported graph pickle")
    console.print("[yellow]The service runs until you press Ctrl+C.[/yellow]")
    return run_command(
        build_serve_routing_argv(gpkg, host=host, port=int(port_text), graph_pickle=pickle_path)
    )


def action_serve_lost() -> int:
    """Start the LoST service interactively.

    Prompts for GeoPackage path, host, and port, then runs the LoST
    service (blocking until Ctrl+C).

    Returns:
        Exit code from run_command (0 on success).
    """
    gpkg = _ask_path("GeoPackage with service boundaries", DEFAULT_OUTPUT)
    host = _ask_path("Host", "0.0.0.0")
    port_text = Prompt.ask("Port", default=str(DEFAULT_LOST_PORT)).strip()
    console.print("[yellow]The service runs until you press Ctrl+C.[/yellow]")
    return run_command(build_serve_lost_argv(gpkg, host=host, port=int(port_text)))


def action_about() -> int:
    """Show the synthgis CLI help interactively.

    Runs the CLI with --help and returns its exit code.

    Returns:
        Exit code from run_command (0 on success).
    """
    return run_command(cli_argv("--help"))


ACTIONS = {
    "1": ("Generate a synthetic town", action_generate),
    "2": ("Validate a GeoPackage", action_validate),
    "3": ("Inspect a GeoPackage (layers & counts)", action_inspect),
    "4": ("Export routing graph pickle", action_export_graph),
    "5": ("Convert buildings to 3D", action_buildings_3d),
    "6": ("Start routing service (blocks until Ctrl+C)", action_serve_routing),
    "7": ("Start LoST service (blocks until Ctrl+C)", action_serve_lost),
    "8": ("Show synthgis CLI help", action_about),
}


def show_banner() -> None:
    """Display the SynthGIS TUI welcome banner."""
    console.print(
        Panel(
            f"[bold]SynthGIS[/bold] v{__version__} — terminal interface\n"
            "Menu-driven wrapper around the [bold]synthgis[/bold] CLI. "
            "Every command is previewed before it runs.\n"
            "[dim]Tip: compare your results against USERS_GUIDE.md / REALISM_GUIDE.md.[/dim]",
            title="🐙 SynthGIS TUI",
            expand=False,
        )
    )


def run_menu() -> int:
    """Interactive main loop. Returns a process exit code."""
    show_banner()
    while True:
        table = Table(title="Main menu", show_header=False)
        table.add_column("Key", style="cyan", justify="center")
        table.add_column("Action")
        for key, (label, _) in ACTIONS.items():
            table.add_row(key, label)
        table.add_row("0", "Quit")
        console.print(table)
        try:
            choice = Prompt.ask("Choose an action", choices=[*ACTIONS, "0"]).strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\nGoodbye.")
            return 0
        if choice == "0":
            console.print("Goodbye.")
            return 0
        _, action = ACTIONS[choice]
        try:
            code = action()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[yellow]Cancelled.[/yellow]")
            continue
        if code != 0:
            console.print(f"[yellow]Command exited with code {code}.[/yellow]")


def main(argv: Sequence[str] | None = None) -> int:
    """Main entry point for the synthgis-tui command-line tool.

    Parses command-line arguments (--version, --check) and either
    prints version info, runs an import check, or opens the interactive
    menu.

    Args:
        argv: Optional command-line arguments (defaults to sys.argv[1:]).

    Returns:
        Exit code (0 on success).
    """
    parser = argparse.ArgumentParser(
        prog="synthgis-tui",
        description="SynthGIS terminal user interface.",
    )
        prog="synthgis-tui",
        description="SynthGIS terminal user interface.",
    )
    parser.add_argument("--version", action="store_true", help="Print the SynthGIS version and exit")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify the TUI and CLI imports without opening the menu, then exit",
    )
    args = parser.parse_args(argv)
    if args.version:
        print(f"SynthGIS v{__version__}")
        return 0
    if args.check:
        # Import the CLI app and the GeoPackage stack the menu relies on.
        import geopandas  # noqa: F401
        import pyogrio  # noqa: F401

        from .cli import app as cli_app  # noqa: F401

        print(f"✅ SynthGIS TUI OK (v{__version__}); synthgis CLI importable.")
        return 0
    return run_menu()


if __name__ == "__main__":
    raise SystemExit(main())
