"""Tvashter ECAD subsystem: Visual Block Diagrams, KiCad 8/9 S-expressions, ERC/DRC, Datasheets, Power & Firmware."""

from .blockmap import (
    ensure_block_diagram,
    load_block_diagram,
    render_wiring_guide,
    set_ecad_mode,
)
from .datasheets import BUILTIN_DATASHEETS, index_datasheets, search_datasheets
from .firmware import generate_firmware
from .kicad import build_kicad_and_fab_pack, verify_electronics
from .power import analyze_power_budget

__all__ = [
    "BUILTIN_DATASHEETS",
    "analyze_power_budget",
    "build_kicad_and_fab_pack",
    "ensure_block_diagram",
    "generate_firmware",
    "index_datasheets",
    "load_block_diagram",
    "render_wiring_guide",
    "search_datasheets",
    "set_ecad_mode",
    "verify_electronics",
]
