"""Tvashter geometric compilation, exporters, importers, DFM, renderer, and verifier."""

from .dfm import FAB_PRESETS, run_dfm_analysis
from .emboss import (
    add_emboss_feature,
    build_emboss_parts,
    list_emboss_features,
    parse_svg_primitives,
    remove_emboss_feature,
)
from .exporters import export_assembly, write_enclosure_stl, write_glb, write_step
from .geometry import MATERIAL_SWATCHES, build_assembly, default_enclosure_parts
from .importers import load_imported_reference_parts, parse_obj, parse_step, parse_stl
from .launcher import launch_external_tool
from .renderer import render_views
from .shapes import TEMPLATE_CATALOG, triangulate_part
from .verifier import measure_parts, verify_assembly

__all__ = [
    "FAB_PRESETS",
    "MATERIAL_SWATCHES",
    "TEMPLATE_CATALOG",
    "add_emboss_feature",
    "build_assembly",
    "build_emboss_parts",
    "default_enclosure_parts",
    "export_assembly",
    "launch_external_tool",
    "list_emboss_features",
    "load_imported_reference_parts",
    "measure_parts",
    "parse_obj",
    "parse_step",
    "parse_stl",
    "parse_svg_primitives",
    "remove_emboss_feature",
    "render_views",
    "run_dfm_analysis",
    "triangulate_part",
    "verify_assembly",
    "write_enclosure_stl",
    "write_glb",
    "write_step",
]
