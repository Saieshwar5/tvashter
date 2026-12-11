"""Tests for Tvashter v1.7.5 Pro WebGL2 Viewport: Perspective Camera, Section Planes, Ray-Triangle Picking & Real Solver Field Interpolation."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tvashter.engine import build_assembly, export_assembly
from tvashter.sim import run_calculix_volumetric_fea, run_elmer_cfd_thermal
from tvashter.workspace import init_project


def test_pro_webgl_ray_picking_field_interpolation_and_surface_measure(tmp_path: Path) -> None:
    proj = tmp_path / "pro_viewport"
    init_project(proj, name="Pro Viewport Device", template="smart-enclosure", empty_workspace=False)
    asm = build_assembly(proj)
    exports = export_assembly(asm, proj)
    fea = run_calculix_volumetric_fea(asm, proj, load_n=25.0)
    cfd = run_elmer_cfd_thermal(asm, proj, power_w=1.8)

    repo_root = Path(__file__).resolve().parents[1]
    webgl_js = repo_root / "src" / "tvashter" / "web" / "vendor" / "tvashter-webgl.js"
    glb_path = proj / exports["glb"]
    fea_field_path = proj / fea["field_path"]
    thermal_field_path = proj / cfd["field_path"]

    # Run real Node.js verification against the actual exported GLB + real CalculiX & 3D FVM field JSONs!
    node_script = r"""
const fs = require("fs");
const assert = require("assert");
const wgl = require(process.argv[1]);
const glb = fs.readFileSync(process.argv[2]);
const feaField = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const thermField = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));

// 1. Parse real GLB
const parsed = wgl.parseGLB(glb);
assert.ok(parsed.meshes.length >= 6, "Expected >= 6 meshes");

// 2. Exact Möller-Trumbore ray-triangle hit & miss
const hitT = wgl.rayTriangleIntersect([0, 0, 10], [0, 0, -1], [-5, -5, 0], [5, -5, 0], [0, 5, 0]);
assert.ok(Math.abs(hitT - 10.0) < 1e-4, "Expected exact t=10 hit, got " + hitT);
const missT = wgl.rayTriangleIntersect([20, 20, 10], [0, 0, -1], [-5, -5, 0], [5, -5, 0], [0, 5, 0]);
assert.strictEqual(missT, null, "Expected ray miss outside triangle");

// 3. Perspective vs Orthographic camera ray construction hits actual enclosure mesh
const env = { length_x: 78, depth_y: 52, height_z: 24 };
const rayP = wgl.buildCameraRay(400, 300, { yaw: 0.68, pitch: 0.52, zoom: 1.0, projection: "perspective" }, 800, 600, env);
const rayO = wgl.buildCameraRay(400, 300, { yaw: 0.68, pitch: 0.52, zoom: 1.0, projection: "ortho" }, 800, 600, env);
assert.ok(Math.abs(Math.hypot(...rayP.dir) - 1.0) < 1e-4);
assert.ok(Math.abs(Math.hypot(...rayO.dir) - 1.0) < 1e-4);

// Intersect perspective center ray against real GLB triangles
let hitCount = 0;
for (const m of parsed.meshes) {
  for (let t = 0; t < m.triangleCount; t++) {
    const i0 = m.indices[t * 3] * 3, i1 = m.indices[t * 3 + 1] * 3, i2 = m.indices[t * 3 + 2] * 3;
    const v0 = [m.positions[i0], m.positions[i0 + 1], m.positions[i0 + 2]];
    const v1 = [m.positions[i1], m.positions[i1 + 1], m.positions[i1 + 2]];
    const v2 = [m.positions[i2], m.positions[i2 + 1], m.positions[i2 + 2]];
    if (wgl.rayTriangleIntersect(rayP.origin, rayP.dir, v0, v1, v2) !== null) hitCount++;
  }
}
assert.ok(hitCount >= 2, "Perspective center ray should hit enclosure triangles, got " + hitCount);

// 4. Real per-vertex FEA stress & Thermal IDW field interpolation on subdivided lid mesh
const lid = parsed.meshes.find(m => m.partId === "enclosure_lid") || parsed.meshes[0];
const subLid = wgl.subdivideMesh(lid.positions, lid.normals, lid.indices, 2);
const vmVals = feaField.nodes.map(n => n.vm_mpa);
const maxVm = Math.max(...vmVals);
const feaScalars = wgl.interpolateFieldToMesh(subLid.positions, feaField.nodes, "vm_mpa", 0.0, maxVm);
assert.strictEqual(feaScalars.length, subLid.vertexCount);
assert.ok(Math.max(...feaScalars) > 0.35 && Math.min(...feaScalars) >= 0.0, "Expected peak center stress > 0.35, got " + Math.max(...feaScalars));

if (thermField.nodes && thermField.nodes.length > 0) {
  const temps = thermField.nodes.map(n => n.temp_c);
  const thScalars = wgl.interpolateFieldToMesh(subLid.positions, thermField.nodes, "temp_c", Math.min(...temps), Math.max(...temps));
  assert.strictEqual(thScalars.length, subLid.vertexCount);
  assert.ok(Math.max(...thScalars) <= 1.0 && Math.min(...thScalars) >= 0.0);
}

// 5. Surface-to-surface 3D Euclidean measurement
const meas = wgl.measureSurfacePoints(
  { partId: "enclosure_base", pointMm: [0, 0, 0] },
  { partId: "enclosure_lid", pointMm: [3, 4, 12] }
);
assert.strictEqual(meas.distanceMm, 13);
console.log(JSON.stringify({ ok: true, hitCount, lidVerts: lid.vertexCount, maxFeaScalar: Number(Math.max(...feaScalars).toFixed(3)) }));
"""
    proc = subprocess.run(
        ["node", "-e", node_script, str(webgl_js), str(glb_path), str(fea_field_path), str(thermal_field_path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, f"Node WebGL test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    summary = json.loads(proc.stdout.strip().splitlines()[-1])
    assert summary["ok"] is True
    assert summary["hitCount"] >= 2
