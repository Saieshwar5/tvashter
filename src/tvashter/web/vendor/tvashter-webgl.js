/**
 * Tvashter Offline WebGL2 Pro Studio PBR Renderer (v1.7.5).
 *
 * Features (100% zero-CDN offline):
 * - Binary glTF 2.0 (.glb) parser (CAD Z-up millimeter coordinates)
 * - Switchable Perspective & Orthographic CAD camera projection
 * - GGX Cook-Torrance PBR studio lighting + procedural HDRI IBL + soft contact shadow floor
 * - Interactive X / Y / Z cross-section clipping plane with crisp interior cut-cap shading
 * - True per-vertex FEA Von Mises Stress & 3D FVM Thermal temperature field mapping (IDW interpolation)
 * - Exact Möller-Trumbore ray-triangle mesh picking & 3D surface-to-surface measurement
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TvashterWebGL = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const GLB_MAGIC = 0x46546c67; // "glTF"
  const CHUNK_JSON = 0x4e4f534a; // "JSON"
  const CHUNK_BIN = 0x004e4942; // "BIN\0"

  function _decodeUtf8(bytes) {
    if (typeof TextDecoder !== "undefined") {
      return new TextDecoder("utf-8").decode(bytes);
    }
    return Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength).toString("utf-8");
  }

  function _readAccessor(gltf, binBytes, accessorIndex) {
    const acc = gltf.accessors[accessorIndex];
    if (!acc) throw new Error("Invalid glTF accessor index: " + accessorIndex);
    const bv = gltf.bufferViews[acc.bufferView];
    if (!bv) throw new Error("Invalid glTF bufferView index: " + acc.bufferView);

    const numComps =
      acc.type === "SCALAR" ? 1 :
      acc.type === "VEC2" ? 2 :
      acc.type === "VEC3" ? 3 :
      acc.type === "VEC4" ? 4 : 1;

    const byteOffset = (bv.byteOffset || 0) + (acc.byteOffset || 0);
    const total = acc.count * numComps;
    const view = new DataView(binBytes.buffer, binBytes.byteOffset + byteOffset);

    if (acc.componentType === 5126) {
      const out = new Float32Array(total);
      for (let i = 0; i < total; i++) out[i] = view.getFloat32(i * 4, true);
      return out;
    }
    if (acc.componentType === 5123) {
      const out = new Uint16Array(total);
      for (let i = 0; i < total; i++) out[i] = view.getUint16(i * 2, true);
      return out;
    }
    if (acc.componentType === 5125) {
      const out = new Uint32Array(total);
      for (let i = 0; i < total; i++) out[i] = view.getUint32(i * 4, true);
      return out;
    }
    throw new Error("Unsupported glTF accessor componentType: " + acc.componentType);
  }

  function parseGLB(input) {
    const u8 = input instanceof Uint8Array
      ? input
      : input instanceof ArrayBuffer
      ? new Uint8Array(input)
      : new Uint8Array(input.buffer, input.byteOffset, input.byteLength);

    if (u8.byteLength < 20) {
      throw new Error("GLB buffer too short (" + u8.byteLength + " bytes)");
    }
    const header = new DataView(u8.buffer, u8.byteOffset, 12);
    const magic = header.getUint32(0, true);
    const version = header.getUint32(4, true);
    const totalLength = header.getUint32(8, true);
    if (magic !== GLB_MAGIC) {
      throw new Error("Invalid GLB magic header: 0x" + magic.toString(16));
    }
    if (version !== 2) {
      throw new Error("Unsupported glTF version: " + version);
    }

    let offset = 12;
    let gltf = null;
    let binBytes = new Uint8Array(0);

    while (offset + 8 <= Math.min(totalLength, u8.byteLength)) {
      const chView = new DataView(u8.buffer, u8.byteOffset + offset, 8);
      const chunkLen = chView.getUint32(0, true);
      const chunkType = chView.getUint32(4, true);
      const dataStart = offset + 8;
      const chunkSlice = u8.subarray(dataStart, dataStart + chunkLen);
      if (chunkType === CHUNK_JSON) {
        gltf = JSON.parse(_decodeUtf8(chunkSlice));
      } else if (chunkType === CHUNK_BIN) {
        binBytes = chunkSlice;
      }
      offset = dataStart + chunkLen;
    }
    if (!gltf) {
      throw new Error("GLB missing JSON chunk");
    }

    const meshesOut = [];
    let totalVertices = 0;
    let totalTriangles = 0;
    const gMin = [Infinity, Infinity, Infinity];
    const gMax = [-Infinity, -Infinity, -Infinity];

    const nodes = gltf.nodes || [];
    for (let ni = 0; ni < nodes.length; ni++) {
      const node = nodes[ni];
      if (node.mesh === undefined || node.mesh === null) continue;
      const mesh = (gltf.meshes || [])[node.mesh];
      if (!mesh || !mesh.primitives || !mesh.primitives.length) continue;

      for (let pi = 0; pi < mesh.primitives.length; pi++) {
        const prim = mesh.primitives[pi];
        const rawPos = _readAccessor(gltf, binBytes, prim.attributes.POSITION);
        const rawNorm =
          prim.attributes.NORMAL !== undefined
            ? _readAccessor(gltf, binBytes, prim.attributes.NORMAL)
            : new Float32Array(rawPos.length);
        let indices;
        if (prim.indices !== undefined) {
          indices = _readAccessor(gltf, binBytes, prim.indices);
        } else {
          const vCount = rawPos.length / 3;
          indices = vCount > 65535 ? new Uint32Array(vCount) : new Uint16Array(vCount);
          for (let i = 0; i < vCount; i++) indices[i] = i;
        }

        const vCount = rawPos.length / 3;
        const posMm = new Float32Array(rawPos.length);
        const normCad = new Float32Array(rawNorm.length);
        const bMin = [Infinity, Infinity, Infinity];
        const bMax = [-Infinity, -Infinity, -Infinity];

        for (let i = 0; i < vCount; i++) {
          const gx = rawPos[i * 3];
          const gy = rawPos[i * 3 + 1];
          const gz = rawPos[i * 3 + 2];
          const cx = gx * 1000.0;
          const cy = -gz * 1000.0;
          const cz = gy * 1000.0;
          posMm[i * 3] = cx;
          posMm[i * 3 + 1] = cy;
          posMm[i * 3 + 2] = cz;

          if (cx < bMin[0]) bMin[0] = cx;
          if (cy < bMin[1]) bMin[1] = cy;
          if (cz < bMin[2]) bMin[2] = cz;
          if (cx > bMax[0]) bMax[0] = cx;
          if (cy > bMax[1]) bMax[1] = cy;
          if (cz > bMax[2]) bMax[2] = cz;

          const nx = rawNorm[i * 3];
          const ny = rawNorm[i * 3 + 1];
          const nz = rawNorm[i * 3 + 2];
          normCad[i * 3] = nx;
          normCad[i * 3 + 1] = -nz;
          normCad[i * 3 + 2] = ny;
        }

        for (let a = 0; a < 3; a++) {
          if (bMin[a] < gMin[a]) gMin[a] = bMin[a];
          if (bMax[a] > gMax[a]) gMax[a] = bMax[a];
        }

        const mat = prim.material !== undefined ? (gltf.materials || [])[prim.material] : null;
        const pbr = (mat && mat.pbrMetallicRoughness) || {};
        const baseColor = pbr.baseColorFactor || [0.55, 0.6, 0.68, 1.0];

        meshesOut.push({
          partId: node.name || mesh.name || "part_" + ni,
          extras: node.extras || {},
          positions: posMm,
          normals: normCad,
          indices: indices,
          vertexCount: vCount,
          triangleCount: Math.floor(indices.length / 3),
          material: {
            name: (mat && mat.name) || "default",
            baseColor: [baseColor[0], baseColor[1], baseColor[2], baseColor[3] !== undefined ? baseColor[3] : 1.0],
            metallic: pbr.metallicFactor !== undefined ? pbr.metallicFactor : 0.1,
            roughness: pbr.roughnessFactor !== undefined ? pbr.roughnessFactor : 0.52,
            alphaMode: (mat && mat.alphaMode) || "OPAQUE",
          },
          boundsMinMm: bMin,
          boundsMaxMm: bMax,
          centerMm: [
            (bMin[0] + bMax[0]) * 0.5,
            (bMin[1] + bMax[1]) * 0.5,
            (bMin[2] + bMax[2]) * 0.5,
          ],
        });
        totalVertices += vCount;
        totalTriangles += Math.floor(indices.length / 3);
      }
    }

    return {
      asset: gltf.asset || { version: "2.0" },
      sceneName: (gltf.scenes && gltf.scenes[0] && gltf.scenes[0].name) || "Assembly",
      meshes: meshesOut,
      totalVertices: totalVertices,
      totalTriangles: totalTriangles,
      boundsMinMm: Number.isFinite(gMin[0]) ? gMin : [0, 0, 0],
      boundsMaxMm: Number.isFinite(gMax[0]) ? gMax : [0, 0, 0],
    };
  }

  /**
   * Exact Möller-Trumbore ray-triangle intersection in 3D millimeter CAD space.
   * Returns distance t > 0 along ray or null on miss.
   */
  function rayTriangleIntersect(origin, dir, v0, v1, v2) {
    const EPS = 1e-7;
    const e1x = v1[0] - v0[0], e1y = v1[1] - v0[1], e1z = v1[2] - v0[2];
    const e2x = v2[0] - v0[0], e2y = v2[1] - v0[1], e2z = v2[2] - v0[2];
    const hx = dir[1] * e2z - dir[2] * e2y;
    const hy = dir[2] * e2x - dir[0] * e2z;
    const hz = dir[0] * e2y - dir[1] * e2x;
    const a = e1x * hx + e1y * hy + e1z * hz;
    if (a > -EPS && a < EPS) return null;
    const f = 1.0 / a;
    const sx = origin[0] - v0[0], sy = origin[1] - v0[1], sz = origin[2] - v0[2];
    const u = f * (sx * hx + sy * hy + sz * hz);
    if (u < 0.0 || u > 1.0) return null;
    const qx = sy * e1z - sz * e1y;
    const qy = sz * e1x - sx * e1z;
    const qz = sx * e1y - sy * e1x;
    const v = f * (dir[0] * qx + dir[1] * qy + dir[2] * qz);
    if (v < 0.0 || u + v > 1.0) return null;
    const t = f * (e2x * qx + e2y * qy + e2z * qz);
    return t > EPS ? t : null;
  }

  /**
   * Inverse-distance-weighted (IDW) interpolation of real nodal FEA (vm_mpa) or
   * 3D FVM thermal (temp_c) solver fields onto every vertex of a GLB mesh.
   * Returns a normalized Float32Array in [0, 1] matching vertexCount.
   */
  function interpolateFieldToMesh(positions, nodes, valueKey, minVal, maxVal) {
    const vCount = Math.floor(positions.length / 3);
    const out = new Float32Array(vCount);
    if (!nodes || !nodes.length || vCount === 0) return out;
    const span = Math.max(1e-6, maxVal - minVal);
    // Subsample dense node clouds gracefully to keep upload under ~5 ms
    const stride = nodes.length > 400 ? Math.ceil(nodes.length / 400) : 1;
    const sampled = [];
    for (let j = 0; j < nodes.length; j += stride) {
      const n = nodes[j];
      const val = n[valueKey];
      if (typeof val === "number" && Number.isFinite(val)) {
        sampled.push([n.x, n.y, n.z, val]);
      }
    }
    if (!sampled.length) return out;

    for (let i = 0; i < vCount; i++) {
      const vx = positions[i * 3];
      const vy = positions[i * 3 + 1];
      const vz = positions[i * 3 + 2];
      // Accumulate inverse-squared-distance weights across closest nodes
      let wSum = 0.0;
      let vSum = 0.0;
      let minD2 = Infinity;
      let nearestVal = minVal;
      for (let j = 0; j < sampled.length; j++) {
        const sn = sampled[j];
        const dx = vx - sn[0];
        const dy = vy - sn[1];
        const dz = vz - sn[2];
        const d2 = dx * dx + dy * dy + dz * dz;
        if (d2 < minD2) {
          minD2 = d2;
          nearestVal = sn[3];
        }
        const w = 1.0 / (d2 + 4.0);
        wSum += w;
        vSum += w * sn[3];
      }
      const val = minD2 < 0.25 ? nearestVal : (wSum > 0 ? vSum / wSum : minVal);
      out[i] = Math.max(0.0, Math.min(1.0, (val - minVal) / span));
    }
    return out;
  }

  /**
   * Midpoint triangle subdivision so coarse planar CAD faces (e.g. 12-triangle plates)
   * render smooth continuous per-vertex FEA stress & CFD thermal contours on the GPU.
   */
  function subdivideMesh(positions, normals, indices, passes) {
    let pos = Array.from(positions);
    let norm = Array.from(normals);
    let idx = Array.from(indices);
    const numPasses = Math.max(0, Math.min(3, passes || 1));

    for (let p = 0; p < numPasses; p++) {
      const nextIdx = [];
      const midCache = new Map();

      function getMid(a, b) {
        const key = a < b ? a + "_" + b : b + "_" + a;
        if (midCache.has(key)) return midCache.get(key);
        const ni = Math.floor(pos.length / 3);
        pos.push(
          (pos[a * 3] + pos[b * 3]) * 0.5,
          (pos[a * 3 + 1] + pos[b * 3 + 1]) * 0.5,
          (pos[a * 3 + 2] + pos[b * 3 + 2]) * 0.5
        );
        const nx = norm[a * 3] + norm[b * 3];
        const ny = norm[a * 3 + 1] + norm[b * 3 + 1];
        const nz = norm[a * 3 + 2] + norm[b * 3 + 2];
        const nl = Math.hypot(nx, ny, nz) || 1.0;
        norm.push(nx / nl, ny / nl, nz / nl);
        midCache.set(key, ni);
        return ni;
      }

      for (let t = 0; t + 2 < idx.length; t += 3) {
        const i0 = idx[t], i1 = idx[t + 1], i2 = idx[t + 2];
        const m01 = getMid(i0, i1);
        const m12 = getMid(i1, i2);
        const m20 = getMid(i2, i0);
        nextIdx.push(i0, m01, m20, m01, i1, m12, m20, m12, i2, m01, m12, m20);
      }
      idx = nextIdx;
    }

    const vCount = Math.floor(pos.length / 3);
    return {
      positions: new Float32Array(pos),
      normals: new Float32Array(norm),
      indices: vCount > 65535 ? new Uint32Array(idx) : new Uint16Array(idx),
      vertexCount: vCount,
    };
  }

  function measureSurfacePoints(hitA, hitB) {
    const a = hitA.pointMm;
    const b = hitB.pointMm;
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const dz = b[2] - a[2];
    return {
      distanceMm: Number(Math.hypot(dx, dy, dz).toFixed(3)),
      deltaMm: [Number(dx.toFixed(3)), Number(dy.toFixed(3)), Number(dz.toFixed(3))],
      pointAMm: a.map(v => Number(v.toFixed(3))),
      pointBMm: b.map(v => Number(v.toFixed(3))),
      partA: hitA.partId,
      partB: hitB.partId,
    };
  }

  /**
   * Compute matching view-space camera ray in CAD world coordinates for a screen click (sx, sy).
   */
  function buildCameraRay(sx, sy, cam, w, h, env) {
    const maxDim = Math.max(env.length_x || 80, env.depth_y || 60, env.height_z || 25, 40);
    const scale = (Math.min(w, h) / (maxDim * 2.15)) * (cam.zoom || 1.0);
    const cx = w * 0.5 + (cam.panX || 0);
    const cy = h * 0.56 + (cam.panY || 0);
    const zMid = (env.height_z || 24) / 2.0;
    const yaw = cam.yaw || 0.68;
    const pitch = cam.pitch || 0.52;
    const persp = cam.projection === "perspective" ? 1.0 : 0.0;
    const camDist = maxDim * 3.8;

    const cyw = Math.cos(yaw), syw = Math.sin(yaw);
    const cp = Math.cos(pitch), sp = Math.sin(pitch);

    function viewToWorld(vx, vy, vz) {
      // Inverse of: y2 = y1*cp - z1*sp; z2 = y1*sp + z1*cp
      const y1 = vy * cp + vz * sp;
      const z1 = -vy * sp + vz * cp;
      // Inverse of: x1 = px*cyw - py*syw; y1 = px*syw + py*cyw
      const px = vx * cyw + y1 * syw;
      const py = -vx * syw + y1 * cyw;
      return [px, py, z1 + zMid];
    }

    const u = (sx - cx) / scale;
    const v = -(sy - cy) / scale;

    if (persp > 0.5) {
      // Eye sits at view-space (0, -camDist, 0) looking along +Y view axis
      const eyeW = viewToWorld(0, -camDist, 0);
      const targetW = viewToWorld(u, 0, v);
      const dx = targetW[0] - eyeW[0];
      const dy = targetW[1] - eyeW[1];
      const dz = targetW[2] - eyeW[2];
      const len = Math.hypot(dx, dy, dz) || 1.0;
      return { origin: eyeW, dir: [dx / len, dy / len, dz / len] };
    }
    const pNear = viewToWorld(u, -1200.0, v);
    const pFar = viewToWorld(u, 1200.0, v);
    const dx = pFar[0] - pNear[0];
    const dy = pFar[1] - pNear[1];
    const dz = pFar[2] - pNear[2];
    const len = Math.hypot(dx, dy, dz) || 1.0;
    return { origin: pNear, dir: [dx / len, dy / len, dz / len] };
  }

  // ===================== WebGL2 PRO STUDIO PBR SHADERS =====================
  const VERT_SRC = `
    attribute vec3 aPos;
    attribute vec3 aNorm;
    attribute float aScalar;

    uniform vec3 uOffset;
    uniform float uYaw;
    uniform float uPitch;
    uniform vec2 uCenter;
    uniform float uScale;
    uniform vec2 uViewport;
    uniform float uZMid;
    uniform float uPerspective;
    uniform float uCamDist;

    varying vec3 vNormalView;
    varying vec3 vWorldPos;
    varying vec3 vLocalPos;
    varying float vScalar;

    void main() {
      vec3 p = aPos + uOffset;
      vWorldPos = p;
      vLocalPos = aPos;
      vScalar = aScalar;

      float px = p.x;
      float py = p.y;
      float pz = p.z - uZMid;

      float cy = cos(uYaw);
      float sy = sin(uYaw);
      float cp = cos(uPitch);
      float sp = sin(uPitch);

      float x1 = px * cy - py * sy;
      float y1 = px * sy + py * cy;
      float z1 = pz;

      float y2 = y1 * cp - z1 * sp;
      float z2 = y1 * sp + z1 * cp;

      float perspFactor = 1.0;
      if (uPerspective > 0.5) {
        perspFactor = uCamDist / max(20.0, uCamDist + y2);
      }

      float sx = uCenter.x + x1 * uScale * perspFactor;
      float syScr = uCenter.y - z2 * uScale * perspFactor;

      float ndcX = (sx / uViewport.x) * 2.0 - 1.0;
      float ndcY = 1.0 - (syScr / uViewport.y) * 2.0;
      float ndcZ = clamp(y2 / 1400.0, -0.95, 0.95);

      gl_Position = vec4(ndcX, ndcY, ndcZ, 1.0);

      float nx1 = aNorm.x * cy - aNorm.y * sy;
      float ny1 = aNorm.x * sy + aNorm.y * cy;
      float nz1 = aNorm.z;
      float ny2 = ny1 * cp - nz1 * sp;
      float nz2 = ny1 * sp + nz1 * cp;
      vNormalView = normalize(vec3(nx1, nz2, -ny2));
    }
  `;

  const FRAG_SRC = `
    precision mediump float;
    varying vec3 vNormalView;
    varying vec3 vWorldPos;
    varying vec3 vLocalPos;
    varying float vScalar;

    uniform vec4 uBaseColor;
    uniform float uMetallic;
    uniform float uRoughness;
    uniform float uSelected;
    uniform float uColliding;
    uniform float uHeatmap;
    uniform float uHasRealField;
    uniform float uThermalMode;
    uniform vec3 uPartCenter;
    uniform vec3 uPartSize;
    uniform float uHeatPeak;
    uniform float uClipEnabled;
    uniform vec3 uClipNormal;
    uniform float uClipOffset;
    uniform float uIsShadowPlane;

    vec3 stressRamp(float t) {
      float x = clamp(t, 0.0, 1.0);
      vec3 c0 = vec3(0.08, 0.36, 0.92);
      vec3 c1 = vec3(0.06, 0.78, 0.65);
      vec3 c2 = vec3(0.95, 0.82, 0.14);
      vec3 c3 = vec3(0.96, 0.22, 0.16);
      if (x < 0.33) return mix(c0, c1, x / 0.33);
      if (x < 0.66) return mix(c1, c2, (x - 0.33) / 0.33);
      return mix(c2, c3, (x - 0.66) / 0.34);
    }

    vec3 thermalRamp(float t) {
      float x = clamp(t, 0.0, 1.0);
      vec3 c0 = vec3(0.10, 0.12, 0.42);
      vec3 c1 = vec3(0.62, 0.14, 0.56);
      vec3 c2 = vec3(0.96, 0.46, 0.12);
      vec3 c3 = vec3(0.99, 0.94, 0.48);
      if (x < 0.33) return mix(c0, c1, x / 0.33);
      if (x < 0.66) return mix(c1, c2, (x - 0.33) / 0.33);
      return mix(c2, c3, (x - 0.66) / 0.34);
    }

    void main() {
      if (uIsShadowPlane > 0.5) {
        float r = length(vLocalPos.xy / max(uPartSize.xy * 0.5, vec2(1.0)));
        float shadow = exp(-r * r * 2.4) * 0.34;
        gl_FragColor = vec4(0.02, 0.03, 0.05, shadow);
        return;
      }

      if (uClipEnabled > 0.5) {
        if (dot(vWorldPos, uClipNormal) > uClipOffset) {
          discard;
        }
      }

      vec3 N = normalize(vNormalView);
      bool backFace = !gl_FrontFacing;
      if (backFace) N = -N;
      vec3 V = vec3(0.0, 0.0, 1.0);

      // Clean cross-section interior hatch shading when sliced open
      if (backFace && uClipEnabled > 0.5) {
        float stripe = step(0.5, fract((vWorldPos.x + vWorldPos.y + vWorldPos.z) * 0.25));
        vec3 cutCol = mix(vec3(0.88, 0.42, 0.12), vec3(0.98, 0.62, 0.24), stripe);
        gl_FragColor = vec4(cutCol, 0.96);
        return;
      }

      vec3 Lkey = normalize(vec3(0.52, 0.68, 0.62));
      vec3 Lfill = normalize(vec3(-0.65, 0.22, 0.45));
      vec3 Lrim = normalize(vec3(0.0, 0.85, -0.52));

      vec3 albedo = uBaseColor.rgb;
      if (uColliding > 0.5) {
        albedo = vec3(0.94, 0.27, 0.27);
      } else if (uHeatmap > 0.5) {
        float fieldVal;
        if (uHasRealField > 0.5) {
          fieldVal = clamp(vScalar, 0.0, 1.0);
        } else {
          vec3 rel = abs(vLocalPos - uPartCenter) / max(uPartSize * 0.5, vec3(0.5));
          float radial = length(rel.xy);
          fieldVal = (clamp(1.0 - radial * 0.72, 0.0, 1.0) * 0.78 + abs(rel.z) * 0.22) * clamp(uHeatPeak, 0.25, 1.0);
        }
        albedo = (uThermalMode > 0.5) ? thermalRamp(fieldVal) : stressRamp(fieldVal);
      }

      // GGX Cook-Torrance microfacet + studio hemisphere IBL approximation
      float rough = clamp(uRoughness, 0.06, 0.98);
      float alphaG = rough * rough;
      float alpha2 = alphaG * alphaG;

      float NdotL = max(dot(N, Lkey), 0.0);
      float NdotV = max(dot(N, V), 0.001);
      vec3 H = normalize(Lkey + V);
      float NdotH = max(dot(N, H), 0.0);
      float denom = (NdotH * NdotH * (alpha2 - 1.0) + 1.0);
      float D = alpha2 / max(0.001, 3.14159 * denom * denom);
      vec3 F0 = mix(vec3(0.04), albedo, clamp(uMetallic, 0.0, 1.0));
      vec3 F = F0 + (1.0 - F0) * pow(1.0 - max(dot(H, V), 0.0), 5.0);
      float k = (rough + 1.0) * (rough + 1.0) / 8.0;
      float G = (NdotL / (NdotL * (1.0 - k) + k)) * (NdotV / (NdotV * (1.0 - k) + k));
      vec3 specGGX = (D * F * G) / max(0.01, 4.0 * NdotV * NdotL + 0.05);

      // Procedural studio softbox IBL reflection along reflected ray R
      vec3 R = reflect(-V, N);
      float skyMix = 0.5 + 0.5 * R.y;
      vec3 studioIBL = mix(vec3(0.12, 0.14, 0.18), vec3(0.52, 0.56, 0.64), skyMix);
      float softbox = smoothstep(0.65, 0.92, dot(R, normalize(vec3(0.3, 0.85, 0.42))));
      studioIBL += vec3(0.65, 0.63, 0.58) * softbox * (1.0 - rough * 0.7);

      float diffFill = max(dot(N, Lfill), 0.0);
      float hemi = 0.5 + 0.5 * N.y;
      vec3 ambient = albedo * mix(vec3(0.16, 0.18, 0.22), vec3(0.36, 0.40, 0.46), hemi);
      vec3 diffuse = albedo * (1.0 - uMetallic * 0.65) * (NdotL * vec3(1.06, 1.02, 0.96) + diffFill * vec3(0.32, 0.38, 0.48));
      float fresnel = pow(1.0 - NdotV, 3.0);
      vec3 rim = vec3(0.34, 0.48, 0.68) * fresnel * (0.28 + 0.45 * max(dot(N, Lrim), 0.0));
      vec3 envSpec = studioIBL * F * (0.35 + 0.65 * uMetallic) * (1.0 - rough * 0.65);

      vec3 color = ambient + diffuse + specGGX * 0.65 + envSpec + rim;

      if (uSelected > 0.5) {
        color = mix(color, vec3(0.98, 0.45, 0.09), 0.24 + 0.24 * fresnel);
      }

      gl_FragColor = vec4(clamp(color, 0.0, 1.0), uBaseColor.a);
    }
  `;

  function _compileShader(gl, type, src) {
    const sh = gl.createShader(type);
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      const err = gl.getShaderInfoLog(sh);
      gl.deleteShader(sh);
      throw new Error("WebGL shader compile error: " + err);
    }
    return sh;
  }

  class TvashterWebGLRenderer {
    constructor(canvas) {
      this.canvas = canvas;
      const attrs = { antialias: true, alpha: true, preserveDrawingBuffer: true };
      const gl = canvas.getContext("webgl2", attrs) || canvas.getContext("webgl", attrs);
      this.gl = gl;
      this.ready = false;
      this.gpuMeshes = [];
      this.parsed = null;
      this.supportsUint32 = false;
      this.activeFieldMeta = null;
      this._shadowBuf = null;

      if (!gl) return;
      this.supportsUint32 = (typeof WebGL2RenderingContext !== "undefined" && gl instanceof WebGL2RenderingContext) || !!gl.getExtension("OES_element_index_uint");

      try {
        const vs = _compileShader(gl, gl.VERTEX_SHADER, VERT_SRC);
        const fs = _compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC);
        const prog = gl.createProgram();
        gl.attachShader(prog, vs);
        gl.attachShader(prog, fs);
        gl.linkProgram(prog);
        if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
          throw new Error(gl.getProgramInfoLog(prog));
        }
        this.program = prog;
        this.loc = {
          aPos: gl.getAttribLocation(prog, "aPos"),
          aNorm: gl.getAttribLocation(prog, "aNorm"),
          aScalar: gl.getAttribLocation(prog, "aScalar"),
          uOffset: gl.getUniformLocation(prog, "uOffset"),
          uYaw: gl.getUniformLocation(prog, "uYaw"),
          uPitch: gl.getUniformLocation(prog, "uPitch"),
          uCenter: gl.getUniformLocation(prog, "uCenter"),
          uScale: gl.getUniformLocation(prog, "uScale"),
          uViewport: gl.getUniformLocation(prog, "uViewport"),
          uZMid: gl.getUniformLocation(prog, "uZMid"),
          uPerspective: gl.getUniformLocation(prog, "uPerspective"),
          uCamDist: gl.getUniformLocation(prog, "uCamDist"),
          uBaseColor: gl.getUniformLocation(prog, "uBaseColor"),
          uMetallic: gl.getUniformLocation(prog, "uMetallic"),
          uRoughness: gl.getUniformLocation(prog, "uRoughness"),
          uSelected: gl.getUniformLocation(prog, "uSelected"),
          uColliding: gl.getUniformLocation(prog, "uColliding"),
          uHeatmap: gl.getUniformLocation(prog, "uHeatmap"),
          uHasRealField: gl.getUniformLocation(prog, "uHasRealField"),
          uThermalMode: gl.getUniformLocation(prog, "uThermalMode"),
          uPartCenter: gl.getUniformLocation(prog, "uPartCenter"),
          uPartSize: gl.getUniformLocation(prog, "uPartSize"),
          uHeatPeak: gl.getUniformLocation(prog, "uHeatPeak"),
          uClipEnabled: gl.getUniformLocation(prog, "uClipEnabled"),
          uClipNormal: gl.getUniformLocation(prog, "uClipNormal"),
          uClipOffset: gl.getUniformLocation(prog, "uClipOffset"),
          uIsShadowPlane: gl.getUniformLocation(prog, "uIsShadowPlane"),
        };

        // Ground contact shadow quad at z = -0.3 mm
        const sp = new Float32Array([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0]);
        const sn = new Float32Array([0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1]);
        const ss = new Float32Array([0, 0, 0, 0]);
        const si = new Uint16Array([0, 1, 2, 0, 2, 3]);
        this._shadowBuf = {
          pos: gl.createBuffer(),
          norm: gl.createBuffer(),
          scalar: gl.createBuffer(),
          idx: gl.createBuffer(),
        };
        gl.bindBuffer(gl.ARRAY_BUFFER, this._shadowBuf.pos);
        gl.bufferData(gl.ARRAY_BUFFER, sp, gl.DYNAMIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, this._shadowBuf.norm);
        gl.bufferData(gl.ARRAY_BUFFER, sn, gl.STATIC_DRAW);
        gl.bindBuffer(gl.ARRAY_BUFFER, this._shadowBuf.scalar);
        gl.bufferData(gl.ARRAY_BUFFER, ss, gl.STATIC_DRAW);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this._shadowBuf.idx);
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, si, gl.STATIC_DRAW);

        this.ready = true;
      } catch (_err) {
        this.ready = false;
      }
    }

    clearBuffers() {
      if (!this.gl) return;
      for (const m of this.gpuMeshes) {
        this.gl.deleteBuffer(m.posBuf);
        this.gl.deleteBuffer(m.normBuf);
        this.gl.deleteBuffer(m.scalarBuf);
        this.gl.deleteBuffer(m.idxBuf);
      }
      this.gpuMeshes = [];
      this.parsed = null;
      this.activeFieldMeta = null;
    }

    loadGLB(arrayBuffer) {
      if (!this.ready) return null;
      this.clearBuffers();
      const parsed = parseGLB(arrayBuffer);
      const gl = this.gl;

      for (const m of parsed.meshes) {
        const posBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
        gl.bufferData(gl.ARRAY_BUFFER, m.positions, gl.STATIC_DRAW);

        const normBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, normBuf);
        gl.bufferData(gl.ARRAY_BUFFER, m.normals, gl.STATIC_DRAW);

        const scalarBuf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, scalarBuf);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(m.vertexCount), gl.DYNAMIC_DRAW);

        const idxBuf = gl.createBuffer();
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf);
        const isU32 = m.indices instanceof Uint32Array;
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.indices, gl.STATIC_DRAW);

        this.gpuMeshes.push({
          partId: m.partId,
          extras: m.extras,
          material: m.material,
          positions: m.positions,
          normals: m.normals,
          indices: m.indices,
          vertexCount: m.vertexCount,
          boundsMinMm: m.boundsMinMm,
          boundsMaxMm: m.boundsMaxMm,
          centerMm: m.centerMm,
          sizeMm: [
            m.boundsMaxMm[0] - m.boundsMinMm[0],
            m.boundsMaxMm[1] - m.boundsMinMm[1],
            m.boundsMaxMm[2] - m.boundsMinMm[2],
          ],
          posBuf: posBuf,
          normBuf: normBuf,
          scalarBuf: scalarBuf,
          idxBuf: idxBuf,
          indexCount: m.indices.length,
          indexType: isU32 && this.supportsUint32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
        });
      }
      this.parsed = parsed;
      return parsed;
    }

    /**
     * Upload real CalculiX FEA nodal stress (`kind="fea"`) or 3D FVM thermal (`kind="thermal"`)
     * onto every mesh vertex buffer for true solver-backed GPU visualization.
     */
    uploadScalarField(fieldData, kind) {
      if (!this.ready || !this.gpuMeshes.length || !fieldData || !fieldData.nodes || !fieldData.nodes.length) {
        this.activeFieldMeta = null;
        return false;
      }
      const gl = this.gl;
      const isThermal = kind === "thermal";
      const key = isThermal ? "temp_c" : "vm_mpa";
      let minV = Infinity, maxV = -Infinity;
      for (let i = 0; i < fieldData.nodes.length; i++) {
        const v = fieldData.nodes[i][key];
        if (typeof v === "number" && Number.isFinite(v)) {
          if (v < minV) minV = v;
          if (v > maxV) maxV = v;
        }
      }
      if (!Number.isFinite(minV)) return false;
      if (!isThermal) minV = 0.0;

      for (const gm of this.gpuMeshes) {
        if (gm.vertexCount < 160 && gm.indexCount <= 240) {
          const sub = subdivideMesh(gm.positions, gm.normals, gm.indices, 2);
          gm.positions = sub.positions;
          gm.normals = sub.normals;
          gm.indices = sub.indices;
          gm.vertexCount = sub.vertexCount;
          gm.indexCount = sub.indices.length;
          gm.indexType = sub.indices instanceof Uint32Array && this.supportsUint32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT;
          gl.bindBuffer(gl.ARRAY_BUFFER, gm.posBuf);
          gl.bufferData(gl.ARRAY_BUFFER, gm.positions, gl.STATIC_DRAW);
          gl.bindBuffer(gl.ARRAY_BUFFER, gm.normBuf);
          gl.bufferData(gl.ARRAY_BUFFER, gm.normals, gl.STATIC_DRAW);
          gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gm.idxBuf);
          gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, gm.indices, gl.STATIC_DRAW);
        }
        const scalars = interpolateFieldToMesh(gm.positions, fieldData.nodes, key, minV, maxV);
        gl.bindBuffer(gl.ARRAY_BUFFER, gm.scalarBuf);
        gl.bufferData(gl.ARRAY_BUFFER, scalars, gl.DYNAMIC_DRAW);
      }
      this.activeFieldMeta = {
        kind: isThermal ? "thermal" : "fea",
        unit: isThermal ? "°C" : "MPa",
        min: Number(minV.toFixed(2)),
        max: Number(maxV.toFixed(2)),
        engine: fieldData.engine || "solver",
      };
      return true;
    }

    /**
     * Exact Möller-Trumbore ray-triangle surface picking across all visible loaded GLB meshes.
     */
    pickSurface(sx, sy, cam, assemblyMeta, opts) {
      if (!this.gpuMeshes.length || !assemblyMeta) return null;
      const rect = this.canvas.getBoundingClientRect();
      const w = Math.max(100, Math.round(rect.width || this.canvas.width));
      const h = Math.max(100, Math.round(rect.height || this.canvas.height));
      const env = assemblyMeta.outer_envelope_mm || { length_x: 80, depth_y: 60, height_z: 25 };
      const zMid = (env.height_z || 24) / 2.0;
      const ray = buildCameraRay(sx, sy, cam, w, h, env);

      const metaById = {};
      for (const p of assemblyMeta.parts || []) metaById[p.part_id] = p;
      const hidden = (opts && opts.hiddenParts) || new Set();
      const cutAmt = ((opts && opts.cutaway) || 0) / 100.0;
      const expAmt = ((opts && opts.explode) || 0) / 100.0;
      const clip = this._computeClipPlane(opts, env);

      let best = null;
      for (const gm of this.gpuMeshes) {
        if (hidden.has(gm.partId)) continue;
        if (cutAmt > 0.35 && gm.partId === "wall_front") continue;
        const meta = metaById[gm.partId] || {};
        const c = meta.center_mm || gm.centerMm;
        const ox = c[0] * expAmt * 0.55;
        const oy = c[1] * expAmt * 0.55;
        const oz = (c[2] - zMid) * expAmt * 0.85 + (meta.cutaway_lift ? cutAmt * 26.0 : 0.0);

        const pos = gm.positions;
        const idx = gm.indices;
        const nTris = Math.floor(idx.length / 3);
        for (let t = 0; t < nTris; t++) {
          const i0 = idx[t * 3] * 3;
          const i1 = idx[t * 3 + 1] * 3;
          const i2 = idx[t * 3 + 2] * 3;
          const v0 = [pos[i0] + ox, pos[i0 + 1] + oy, pos[i0 + 2] + oz];
          const v1 = [pos[i1] + ox, pos[i1 + 1] + oy, pos[i1 + 2] + oz];
          const v2 = [pos[i2] + ox, pos[i2 + 1] + oy, pos[i2 + 2] + oz];
          const dist = rayTriangleIntersect(ray.origin, ray.dir, v0, v1, v2);
          if (dist !== null && (!best || dist < best.distance)) {
            const hitPt = [
              ray.origin[0] + ray.dir[0] * dist,
              ray.origin[1] + ray.dir[1] * dist,
              ray.origin[2] + ray.dir[2] * dist,
            ];
            if (clip.enabled && (hitPt[0] * clip.normal[0] + hitPt[1] * clip.normal[1] + hitPt[2] * clip.normal[2]) > clip.offset) {
              continue;
            }
            best = {
              partId: gm.partId,
              part: meta.part_id ? meta : null,
              pointMm: hitPt,
              normal: [gm.normals[i0], gm.normals[i0 + 1], gm.normals[i0 + 2]],
              distance: dist,
              triangleIndex: t,
            };
          }
        }
      }
      return best;
    }

    _computeClipPlane(opts, env) {
      const axis = (opts && opts.sectionAxis) || "none";
      if (axis !== "x" && axis !== "y" && axis !== "z") {
        return { enabled: false, normal: [0, 0, 1], offset: 1e6 };
      }
      const pos = opts && opts.sectionPos !== undefined ? Number(opts.sectionPos) : 0.5;
      const gMin = (this.parsed && this.parsed.boundsMinMm) || [-(env.length_x || 80) / 2, -(env.depth_y || 60) / 2, 0];
      const gMax = (this.parsed && this.parsed.boundsMaxMm) || [(env.length_x || 80) / 2, (env.depth_y || 60) / 2, env.height_z || 25];
      if (axis === "x") return { enabled: true, normal: [1, 0, 0], offset: gMin[0] + (gMax[0] - gMin[0]) * pos };
      if (axis === "y") return { enabled: true, normal: [0, 1, 0], offset: gMin[1] + (gMax[1] - gMin[1]) * pos };
      return { enabled: true, normal: [0, 0, 1], offset: gMin[2] + (gMax[2] - gMin[2]) * pos };
    }

    render(cam, assemblyMeta, opts) {
      if (!this.ready || !assemblyMeta) return false;
      const gl = this.gl;
      const rect = this.canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      const w = Math.max(100, Math.round(rect.width || this.canvas.width));
      const h = Math.max(100, Math.round(rect.height || this.canvas.height));
      if (this.canvas.width !== Math.round(w * dpr) || this.canvas.height !== Math.round(h * dpr)) {
        this.canvas.width = Math.round(w * dpr);
        this.canvas.height = Math.round(h * dpr);
      }

      gl.viewport(0, 0, this.canvas.width, this.canvas.height);
      gl.clearColor(0.0, 0.0, 0.0, 0.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.depthFunc(gl.LEQUAL);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

      const env = assemblyMeta.outer_envelope_mm || { length_x: 80, depth_y: 60, height_z: 25 };
      const maxDim = Math.max(env.length_x || 80, env.depth_y || 60, env.height_z || 25, 40);
      const scale = (Math.min(w, h) / (maxDim * 2.15)) * (cam.zoom || 1.0);
      const cx = w * 0.5 + (cam.panX || 0);
      const cy = h * 0.56 + (cam.panY || 0);
      const zMid = (env.height_z || 24) / 2.0;
      const isPersp = cam.projection === "perspective" ? 1.0 : 0.0;
      const camDist = maxDim * 3.8;

      const metaById = {};
      for (const p of assemblyMeta.parts || []) metaById[p.part_id] = p;

      const hidden = opts.hiddenParts || new Set();
      const colliding = new Set(opts.collidingIds || []);
      const cutAmt = (opts.cutaway || 0) / 100.0;
      const expAmt = (opts.explode || 0) / 100.0;
      const heatPeak = opts.heatPeak !== undefined ? opts.heatPeak : 0.72;
      const heatMode = opts.heatmapMode || (opts.heatmap ? "fea" : "off");
      const heatOn = heatMode !== "off" ? 1.0 : 0.0;
      const thermalMode = heatMode === "thermal" ? 1.0 : 0.0;
      const hasRealField = (this.activeFieldMeta && this.activeFieldMeta.kind === heatMode) ? 1.0 : 0.0;
      const clip = this._computeClipPlane(opts, env);

      gl.useProgram(this.program);
      gl.uniform1f(this.loc.uYaw, cam.yaw || 0.68);
      gl.uniform1f(this.loc.uPitch, cam.pitch || 0.52);
      gl.uniform2f(this.loc.uCenter, cx, cy);
      gl.uniform1f(this.loc.uScale, scale);
      gl.uniform2f(this.loc.uViewport, w, h);
      gl.uniform1f(this.loc.uZMid, zMid);
      gl.uniform1f(this.loc.uPerspective, isPersp);
      gl.uniform1f(this.loc.uCamDist, camDist);
      gl.uniform1f(this.loc.uHeatmap, heatOn);
      gl.uniform1f(this.loc.uHasRealField, hasRealField);
      gl.uniform1f(this.loc.uThermalMode, thermalMode);
      gl.uniform1f(this.loc.uHeatPeak, heatPeak);
      gl.uniform1f(this.loc.uClipEnabled, clip.enabled ? 1.0 : 0.0);
      gl.uniform3f(this.loc.uClipNormal, clip.normal[0], clip.normal[1], clip.normal[2]);
      gl.uniform1f(this.loc.uClipOffset, clip.offset);

      // 1. Soft studio ground contact shadow disc beneath product at z = -0.3 mm
      if (this._shadowBuf && !opts.wireframe) {
        const sx = (env.length_x || 80) * 0.9;
        const sy = (env.depth_y || 60) * 0.9;
        const floorZ = ((this.parsed && this.parsed.boundsMinMm[2]) || 0) - 0.3;
        const verts = new Float32Array([-sx, -sy, floorZ, sx, -sy, floorZ, sx, sy, floorZ, -sx, sy, floorZ]);
        gl.depthMask(false);
        gl.uniform1f(this.loc.uIsShadowPlane, 1.0);
        gl.uniform3f(this.loc.uOffset, 0, 0, 0);
        gl.uniform3f(this.loc.uPartSize, sx * 2.0, sy * 2.0, 1.0);
        gl.bindBuffer(gl.ARRAY_BUFFER, this._shadowBuf.pos);
        gl.bufferData(gl.ARRAY_BUFFER, verts, gl.DYNAMIC_DRAW);
        gl.enableVertexAttribArray(this.loc.aPos);
        gl.vertexAttribPointer(this.loc.aPos, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, this._shadowBuf.norm);
        gl.enableVertexAttribArray(this.loc.aNorm);
        gl.vertexAttribPointer(this.loc.aNorm, 3, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, this._shadowBuf.scalar);
        gl.enableVertexAttribArray(this.loc.aScalar);
        gl.vertexAttribPointer(this.loc.aScalar, 1, gl.FLOAT, false, 0, 0);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this._shadowBuf.idx);
        gl.drawElements(gl.TRIANGLES, 6, gl.UNSIGNED_SHORT, 0);
        gl.depthMask(true);
      }

      gl.uniform1f(this.loc.uIsShadowPlane, 0.0);

      // 2. Draw opaque parts first, translucent / cutaway parts second
      const drawOrder = this.gpuMeshes.slice().sort((a, b) => {
        const pa = metaById[a.partId] || {};
        const pb = metaById[b.partId] || {};
        const ta = (opts.xray || (pa.cutaway_lift && cutAmt > 0.1)) ? 1 : 0;
        const tb = (opts.xray || (pb.cutaway_lift && cutAmt > 0.1)) ? 1 : 0;
        return ta - tb;
      });

      for (const gm of drawOrder) {
        if (hidden.has(gm.partId)) continue;
        if (cutAmt > 0.35 && gm.partId === "wall_front") continue;
        const meta = metaById[gm.partId] || {};
        const c = meta.center_mm || gm.centerMm;

        const ex = c[0] * expAmt * 0.55;
        const ey = c[1] * expAmt * 0.55;
        const ez = (c[2] - zMid) * expAmt * 0.85 + (meta.cutaway_lift ? cutAmt * 26.0 : 0.0);

        const base = gm.material.baseColor;
        const alpha = opts.xray ? 0.32 : (meta.cutaway_lift && cutAmt > 0.1 ? 0.52 : base[3]);

        gl.depthMask(alpha >= 0.98);
        gl.uniform3f(this.loc.uOffset, ex, ey, ez);
        gl.uniform4f(this.loc.uBaseColor, base[0], base[1], base[2], alpha);
        gl.uniform1f(this.loc.uMetallic, gm.material.metallic);
        gl.uniform1f(this.loc.uRoughness, gm.material.roughness);
        gl.uniform1f(this.loc.uSelected, opts.selectedPartId === gm.partId ? 1.0 : 0.0);
        gl.uniform1f(this.loc.uColliding, colliding.has(gm.partId) ? 1.0 : 0.0);
        gl.uniform3f(this.loc.uPartCenter, gm.centerMm[0], gm.centerMm[1], gm.centerMm[2]);
        gl.uniform3f(this.loc.uPartSize, gm.sizeMm[0], gm.sizeMm[1], gm.sizeMm[2]);

        gl.bindBuffer(gl.ARRAY_BUFFER, gm.posBuf);
        gl.enableVertexAttribArray(this.loc.aPos);
        gl.vertexAttribPointer(this.loc.aPos, 3, gl.FLOAT, false, 0, 0);

        gl.bindBuffer(gl.ARRAY_BUFFER, gm.normBuf);
        gl.enableVertexAttribArray(this.loc.aNorm);
        gl.vertexAttribPointer(this.loc.aNorm, 3, gl.FLOAT, false, 0, 0);

        gl.bindBuffer(gl.ARRAY_BUFFER, gm.scalarBuf);
        gl.enableVertexAttribArray(this.loc.aScalar);
        gl.vertexAttribPointer(this.loc.aScalar, 1, gl.FLOAT, false, 0, 0);

        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gm.idxBuf);
        gl.drawElements(
          opts.wireframe ? gl.LINES : gl.TRIANGLES,
          gm.indexCount,
          gm.indexType,
          0
        );
      }
      gl.depthMask(true);
      return true;
    }
  }

  return {
    parseGLB: parseGLB,
    rayTriangleIntersect: rayTriangleIntersect,
    interpolateFieldToMesh: interpolateFieldToMesh,
    subdivideMesh: subdivideMesh,
    measureSurfacePoints: measureSurfacePoints,
    buildCameraRay: buildCameraRay,
    TvashterWebGLRenderer: TvashterWebGLRenderer,
  };
});
