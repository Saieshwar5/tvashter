"""Tvashter geometric compilation, exporters, importers, DFM, renderer, and verifier."""

from .brep import (
    add_brep_feature,
    build_brep_feature_parts,
    compile_build123d_step,
    generate_build123d_script,
    list_brep_features,
    write_3mf,
)
from .csg_kernel import (
    apply_boolean_op,
    build_chamfered_box_part,
    build_extruded_polygon_part,
    build_lofted_part,
    build_revolved_part,
    evaluate_bezier_spline,
    has_manifold3d,
    inspect_mesh_watertight,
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
from .feature_tree import (
    add_tree_feature,
    delete_tree_feature,
    execute_feature_tree,
    load_feature_tree,
    set_feature_rollback,
    update_tree_feature,
)
from .geometry import MATERIAL_SWATCHES, build_assembly, default_enclosure_parts
from .importers import load_imported_reference_parts, parse_obj, parse_step, parse_stl
from .launcher import launch_external_tool
from .renderer import render_views
from .shapes import TEMPLATE_CATALOG, triangulate_part
from .sketch import get_sketch, list_sketches, save_sketch, solve_sketch
from .slicer import detect_native_slicer, parse_gcode_metadata, slice_assembly
from .verifier import measure_parts, verify_assembly

__all__ = [
    "FAB_PRESETS",
    "MATERIAL_SWATCHES",
    "TEMPLATE_CATALOG",
    "add_brep_feature",
    "add_emboss_feature",
    "add_tree_feature",
    "apply_boolean_op",
    "build_assembly",
    "build_brep_feature_parts",
    "build_chamfered_box_part",
    "build_emboss_parts",
    "build_extruded_polygon_part",
    "build_lofted_part",
    "build_revolved_part",
    "compile_build123d_step",
    "default_enclosure_parts",
    "delete_tree_feature",
    "detect_native_slicer",
    "evaluate_bezier_spline",
    "execute_feature_tree",
    "export_assembly",
    "generate_build123d_script",
    "get_sketch",
    "has_manifold3d",
    "inspect_mesh_watertight",
    "launch_external_tool",
    "list_brep_features",
    "list_emboss_features",
    "list_sketches",
    "load_feature_tree",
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
    "save_sketch",
    "set_feature_rollback",
    "slice_assembly",
    "solve_sketch",
    "triangulate_part",
    "update_tree_feature",
    "verify_assembly",
    "write_3mf",
    "write_enclosure_stl",
    "write_glb",
    "write_step",
]
