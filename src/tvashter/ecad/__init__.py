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
from .firmware import generate_firmware
from .kicad import build_kicad_and_fab_pack, verify_electronics
from .power import analyze_power_budget

__all__ = [
    "BUILTIN_DATASHEETS",
    "analyze_power_budget",
    "autoroute_project_pcb",
    "build_kicad_and_fab_pack",
    "ensure_block_diagram",
    "generate_firmware",
    "index_datasheets",
    "load_block_diagram",
    "render_wiring_guide",
    "route_pcb_netlist",
    "run_pcb_mechanical_cosim",
    "search_datasheets",
    "set_ecad_mode",
    "verify_electronics",
]
