/**
 * Tvashter Offline WebGL2 PBR Binary .GLB (glTF 2.0) Parser & Studio GPU Renderer.
 * Zero CDN dependencies — works 100% offline in Chromium/Firefox/Tauri and exports
 * parseGLB() cleanly for Node.js verification tests.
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

  /**
   * Parse a binary glTF 2.0 (.glb) buffer into ready-to-upload mesh buffers in millimeter CAD coordinates
   * (X = length, Y = depth, Z = height-up), reversing the glTF Y-up meters transform.
   */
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

        // Convert glTF Y-up meters (x, y, z) -> Tvashter Z-up millimeters (x*1000, -z*1000, y*1000)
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

  // ===================== WebGL2 PBR STUDIO SHADERS =====================
  const VERT_SRC = `
    attribute vec3 aPos;
    attribute vec3 aNorm;

    uniform vec3 uOffset;
    uniform float uYaw;
    uniform float uPitch;
    uniform vec2 uCenter;
    uniform float uScale;
    uniform vec2 uViewport;
    uniform float uZMid;

    varying vec3 vNormalView;
    varying vec3 vLocalPos;

    void main() {
      vec3 p = aPos + uOffset;
      float px = p.x;
      float py = p.y;
      float pz = p.z - uZMid;

      float cy = cos(uYaw);
      float sy = sin(uYaw);
      float cp = cos(uPitch);
      float sp = sin(uPitch);

      // Exact match to Tvashter Studio 2D project3D()
      float x1 = px * cy - py * sy;
      float y1 = px * sy + py * cy;
      float z1 = pz;

      float y2 = y1 * cp - z1 * sp;
      float z2 = y1 * sp + z1 * cp;

      float sx = uCenter.x + x1 * uScale;
      float syScr = uCenter.y - z2 * uScale;

      float ndcX = (sx / uViewport.x) * 2.0 - 1.0;
      float ndcY = 1.0 - (syScr / uViewport.y) * 2.0;
      // Normalize depth cleanly to [-0.95, 0.95] so near-closer wins Z-test (smaller ndcZ = closer)
      float ndcZ = clamp(y2 / 1200.0, -0.95, 0.95);

      gl_Position = vec4(ndcX, ndcY, ndcZ, 1.0);

      // Rotate surface normal into view frame
      float nx1 = aNorm.x * cy - aNorm.y * sy;
      float ny1 = aNorm.x * sy + aNorm.y * cy;
      float nz1 = aNorm.z;
      float ny2 = ny1 * cp - nz1 * sp;
      float nz2 = ny1 * sp + nz1 * cp;
      vNormalView = normalize(vec3(nx1, nz2, -ny2));
      vLocalPos = aPos;
    }
  `;

  const FRAG_SRC = `
    precision mediump float;
    varying vec3 vNormalView;
    varying vec3 vLocalPos;

    uniform vec4 uBaseColor;
    uniform float uMetallic;
    uniform float uRoughness;
    uniform float uSelected;
    uniform float uColliding;
    uniform float uHeatmap;
    uniform vec3 uPartCenter;
    uniform vec3 uPartSize;
    uniform float uHeatPeak;

    vec3 heatRamp(float t) {
      float x = clamp(t, 0.0, 1.0);
      vec3 c0 = vec3(0.08, 0.36, 0.92); // Cool blue
      vec3 c1 = vec3(0.06, 0.78, 0.65); // Cyan-teal
      vec3 c2 = vec3(0.95, 0.82, 0.14); // Warm yellow
      vec3 c3 = vec3(0.96, 0.22, 0.16); // Peak stress red
      if (x < 0.33) return mix(c0, c1, x / 0.33);
      if (x < 0.66) return mix(c1, c2, (x - 0.33) / 0.33);
      return mix(c2, c3, (x - 0.66) / 0.34);
    }

    void main() {
      vec3 N = normalize(vNormalView);
      if (!gl_FrontFacing) N = -N;
      vec3 V = vec3(0.0, 0.0, 1.0);

      // 3-point studio lighting: warm key, cool fill, crisp rim
      vec3 Lkey = normalize(vec3(0.52, 0.68, 0.62));
      vec3 Lfill = normalize(vec3(-0.65, 0.22, 0.45));
      vec3 Lrim = normalize(vec3(0.0, 0.85, -0.52));

      vec3 albedo = uBaseColor.rgb;
      if (uColliding > 0.5) {
        albedo = vec3(0.94, 0.27, 0.27);
      } else if (uHeatmap > 0.5) {
        // Clamped-plate bending stress intensity: highest near mid-span and supports
        vec3 rel = abs(vLocalPos - uPartCenter) / max(uPartSize * 0.5, vec3(0.5));
        float radial = length(rel.xy);
        float bend = clamp(1.0 - radial * 0.72, 0.0, 1.0) * 0.78 + abs(rel.z) * 0.22;
        albedo = heatRamp(bend * clamp(uHeatPeak, 0.25, 1.0));
      }

      float diffKey = max(dot(N, Lkey), 0.0);
      float diffFill = max(dot(N, Lfill), 0.0);
      float hemi = 0.5 + 0.5 * N.y;

      vec3 H = normalize(Lkey + V);
      float shininess = mix(96.0, 10.0, clamp(uRoughness, 0.05, 1.0));
      float spec = pow(max(dot(N, H), 0.0), shininess);
      vec3 specColor = mix(vec3(0.24), albedo * 1.15, clamp(uMetallic, 0.0, 1.0));

      float fresnel = pow(1.0 - max(dot(N, V), 0.0), 3.0);
      vec3 rim = vec3(0.32, 0.46, 0.66) * fresnel * (0.28 + 0.45 * max(dot(N, Lrim), 0.0));

      vec3 ambient = albedo * mix(vec3(0.18, 0.20, 0.24), vec3(0.38, 0.42, 0.48), hemi);
      vec3 diffuse = albedo * (1.0 - uMetallic * 0.45) * (diffKey * vec3(1.05, 1.01, 0.96) + diffFill * vec3(0.32, 0.38, 0.48));
      vec3 color = ambient + diffuse + specColor * spec * (0.65 + 0.6 * uMetallic) + rim;

      if (uSelected > 0.5) {
        color = mix(color, vec3(0.98, 0.45, 0.09), 0.22 + 0.22 * fresnel);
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
          uOffset: gl.getUniformLocation(prog, "uOffset"),
          uYaw: gl.getUniformLocation(prog, "uYaw"),
          uPitch: gl.getUniformLocation(prog, "uPitch"),
          uCenter: gl.getUniformLocation(prog, "uCenter"),
          uScale: gl.getUniformLocation(prog, "uScale"),
          uViewport: gl.getUniformLocation(prog, "uViewport"),
          uZMid: gl.getUniformLocation(prog, "uZMid"),
          uBaseColor: gl.getUniformLocation(prog, "uBaseColor"),
          uMetallic: gl.getUniformLocation(prog, "uMetallic"),
          uRoughness: gl.getUniformLocation(prog, "uRoughness"),
          uSelected: gl.getUniformLocation(prog, "uSelected"),
          uColliding: gl.getUniformLocation(prog, "uColliding"),
          uHeatmap: gl.getUniformLocation(prog, "uHeatmap"),
          uPartCenter: gl.getUniformLocation(prog, "uPartCenter"),
          uPartSize: gl.getUniformLocation(prog, "uPartSize"),
          uHeatPeak: gl.getUniformLocation(prog, "uHeatPeak"),
        };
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
        this.gl.deleteBuffer(m.idxBuf);
      }
      this.gpuMeshes = [];
      this.parsed = null;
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

        const idxBuf = gl.createBuffer();
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, idxBuf);
        const isU32 = m.indices instanceof Uint32Array;
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.indices, gl.STATIC_DRAW);

        this.gpuMeshes.push({
          partId: m.partId,
          extras: m.extras,
          material: m.material,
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
          idxBuf: idxBuf,
          indexCount: m.indices.length,
          indexType: isU32 && this.supportsUint32 ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
        });
      }
      this.parsed = parsed;
      return parsed;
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

      const metaById = {};
      for (const p of assemblyMeta.parts || []) {
        metaById[p.part_id] = p;
      }

      const hidden = opts.hiddenParts || new Set();
      const colliding = new Set(opts.collidingIds || []);
      const cutAmt = (opts.cutaway || 0) / 100.0;
      const expAmt = (opts.explode || 0) / 100.0;
      const heatPeak = opts.heatPeak !== undefined ? opts.heatPeak : 0.72;

      gl.useProgram(this.program);
      gl.uniform1f(this.loc.uYaw, cam.yaw || 0.68);
      gl.uniform1f(this.loc.uPitch, cam.pitch || 0.52);
      gl.uniform2f(this.loc.uCenter, cx, cy);
      gl.uniform1f(this.loc.uScale, scale);
      gl.uniform2f(this.loc.uViewport, w, h);
      gl.uniform1f(this.loc.uZMid, zMid);
      gl.uniform1f(this.loc.uHeatmap, opts.heatmap ? 1.0 : 0.0);
      gl.uniform1f(this.loc.uHeatPeak, heatPeak);

      // Draw opaque parts first, translucent / cutaway parts second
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
    TvashterWebGLRenderer: TvashterWebGLRenderer,
  };
});
