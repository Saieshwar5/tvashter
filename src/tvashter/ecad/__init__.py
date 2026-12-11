"""Tvashter ECAD subsystem: Visual Block Diagrams, KiCad 8/9 S-expressions, ERC/DRC, Datasheets, Power & Firmware."""

from .autorouter import autoroute_project_pcb, route_pcb_netlist
from .blockmap import (
    ensure_block_diagram,
    load_block_diagram,
    render_wiring_guide,
    set_ecad_mode,
)
from .cosim import run_pcb_mechanical_cosim
from .datasheets import BUILTIN_DATASHEETS, index_datasheets, search_datasheets
from .drc import run_spatial_drc, segment_distance_mm
from .firmware import generate_firmware
from .footprints import (
    FOOTPRINT_PADS,
    calculate_diff_pair_impedance,
    calculate_microstrip_impedance,
    compile_pin_level_netlist,
    resolve_footprint_pads,
    solve_diff_pair_geometry,
)
from .kicad import build_kicad_and_fab_pack, verify_electronics
from .power import analyze_power_budget
from .roundtrip import parse_kicad_pcb, sync_from_kicad_pcb

__all__ = [
    "BUILTIN_DATASHEETS",
    "FOOTPRINT_PADS",
    "analyze_power_budget",
    "autoroute_project_pcb",
    "build_kicad_and_fab_pack",
    "calculate_diff_pair_impedance",
    "calculate_microstrip_impedance",
    "compile_pin_level_netlist",
    "ensure_block_diagram",
    "generate_firmware",
    "index_datasheets",
    "load_block_diagram",
    "parse_kicad_pcb",
    "render_wiring_guide",
    "resolve_footprint_pads",
    "route_pcb_netlist",
    "run_pcb_mechanical_cosim",
    "run_spatial_drc",
    "search_datasheets",
    "segment_distance_mm",
    "set_ecad_mode",
    "solve_diff_pair_geometry",
    "sync_from_kicad_pcb",
    "verify_electronics",
]
