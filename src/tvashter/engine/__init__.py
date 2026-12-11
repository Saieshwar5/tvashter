"""Tvashter geometric compilation, exporters, importers, DFM, renderer, and verifier."""

from .brep import (
    add_brep_feature,
    build_brep_feature_parts,
    compile_build123d_step,
    generate_build123d_script,
    list_brep_features,
    write_3mf,
)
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
from .slicer import detect_native_slicer, parse_gcode_metadata, slice_assembly
from .verifier import measure_parts, verify_assembly

__all__ = [
    "FAB_PRESETS",
    "MATERIAL_SWATCHES",
    "TEMPLATE_CATALOG",
    "add_brep_feature",
    "add_emboss_feature",
    "build_assembly",
    "build_brep_feature_parts",
    "build_emboss_parts",
    "compile_build123d_step",
    "default_enclosure_parts",
    "detect_native_slicer",
    "export_assembly",
    "generate_build123d_script",
    "launch_external_tool",
    "list_brep_features",
    "list_emboss_features",
    "load_imported_reference_parts",
    "measure_parts",
    "parse_gcode_metadata",
    "parse_obj",
    "parse_step",
    "parse_stl",
    "parse_svg_primitives",
    "remove_emboss_feature",
    "render_views",
    "run_dfm_analysis",
    "slice_assembly",
    "triangulate_part",
    "verify_assembly",
    "write_3mf",
    "write_enclosure_stl",
    "write_glb",
    "write_step",
]
