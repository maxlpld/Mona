// 0.25: the 3D view of the CAD page (three.js). Turn with one finger or the left button, move with two fingers or the
// right button (or Shift), zoom with a pinch or the wheel (towards the pointer). It draws only when something changes,
// so it costs nothing while you read. Colours follow the theme (Mona's black and white by default).
import * as THREE from '../../vendor/three/three.module.js';

const css = (name, fallback) => {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return v || fallback;
};

export const VIEWS = {
  iso: { dir: [1, -1, 0.8], up: [0, 0, 1], label: 'Isometric' },
  front: { dir: [0, -1, 0], up: [0, 0, 1], label: 'Front' },
  back: { dir: [0, 1, 0], up: [0, 0, 1], label: 'Back' },
  top: { dir: [0, 0, 1], up: [0, 1, 0], label: 'Top' },
  bottom: { dir: [0, 0, -1], up: [0, -1, 0], label: 'Bottom' },
  right: { dir: [1, 0, 0], up: [0, 0, 1], label: 'Right' },
  left: { dir: [-1, 0, 0], up: [0, 0, 1], label: 'Left' },
};

// 0.26.2: a window without 3D graphics still opens the part: sketches, features, sizes and printing work, only the
// shaded picture is missing (and the page says so)
function flatRenderer(host) {
  const canvas = document.createElement('canvas');
  const size = { x: 1, y: 1 };
  host.append(Object.assign(document.createElement('div'), { className: 'cad-flat small-text', textContent: 'This window has no 3D graphics, so the part is not drawn. Sketching, building, exporting and printing work.' }));
  return { domElement: canvas, flat: true, setPixelRatio() {}, setSize(w, h) { size.x = w; size.y = h; canvas.width = w; canvas.height = h; }, getSize(v) { return v.set(size.x, size.y); }, render() {}, dispose() { host.querySelector('.cad-flat')?.remove(); }, forceContextLoss() {} };
}

export class Viewer {
  constructor(host, hooks = {}) {
    this.host = host;
    this.hooks = hooks;
    try { this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false }); } catch { this.renderer = flatRenderer(host); }
    this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
    this.renderer.localClippingEnabled = true;
    this.canvas = this.renderer.domElement;
    this.canvas.className = 'cad-canvas';
    this.canvas.setAttribute('aria-label', '3D view of the part');
    this.canvas.tabIndex = 0;
    host.append(this.canvas);
    this.canvas.addEventListener('webglcontextrestored', () => this.render());        // a tablet takes it away in the background
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100000);
    this.camera.up.set(0, 0, 1);
    this.target = new THREE.Vector3();
    this.camera.position.set(120, -120, 100);
    this.camera.lookAt(this.target);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8a8a, 1.6));
    this.key = new THREE.DirectionalLight(0xffffff, 1.4);
    this.scene.add(this.key);
    this.fill = new THREE.DirectionalLight(0xffffff, 0.5);
    this.scene.add(this.fill);
    this.partGroup = new THREE.Group();
    this.sketchGroup = new THREE.Group();
    this.markGroup = new THREE.Group();
    this.helperGroup = new THREE.Group();
    this.scene.add(this.helperGroup, this.partGroup, this.sketchGroup, this.markGroup);
    this.bodies = [];
    this.clip = null;
    this.bounds = null;
    this.theme();
    this.bindInput();
    this.resizeObs = new ResizeObserver(() => this.resize());
    this.resizeObs.observe(host);
    this.resize();
  }

  destroy() {
    this.resizeObs.disconnect();
    this.renderer.dispose();
    this.renderer.forceContextLoss();                    // a phone has only a few 3D views to give
    this.canvas.remove();
  }

  // ------------------------------------------------------------ colours
  theme() {
    const dark = matchMedia('(prefers-color-scheme: dark)').matches && document.documentElement.dataset.theme !== 'light' || document.documentElement.dataset.theme === 'dark';
    this.colors = {
      bg: new THREE.Color(css('--window', dark ? '#0E0E0E' : '#FFFFFF')),
      part: new THREE.Color(dark ? '#B9B9B9' : '#D9D9D9'),
      edge: new THREE.Color(css('--text', dark ? '#EDEDED' : '#111111')),
      accent: new THREE.Color(css('--accent', '#C8673A')),
      grid: new THREE.Color(css('--border', dark ? '#333' : '#DDD')),
      sketch: new THREE.Color(css('--text', '#111')),
      muted: new THREE.Color(css('--muted', '#777')),
    };
    this.scene.background = this.colors.bg;
    this.drawHelpers();
    for (const b of this.bodies) { this.paint(b.mesh.material, b.data.color); b.lines.material.color.copy(this.colors.edge); }
    this.render();
  }

  // 0.26: a part keeps the colour its model gives it; without one it has the colour of the theme
  paint(material, color) { if (color) material.color.set(color); else material.color.copy(this.colors.part); }

  drawHelpers(size = 100) {
    this.helperGroup.clear();
    const step = Math.pow(10, Math.floor(Math.log10(Math.max(1, size / 4))));
    const half = Math.ceil(size / step) * step;
    const pts = [];
    for (let v = -half; v <= half + 1e-9; v += step) pts.push(-half, v, 0, half, v, 0, v, -half, 0, v, half, 0);
    const grid = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(pts, 3)),
      new THREE.LineBasicMaterial({ color: this.colors.grid, transparent: true, opacity: 0.55 }));
    grid.renderOrder = -1;
    this.helperGroup.add(grid);
    const axis = (to, color) => new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(...to)]),
      new THREE.LineBasicMaterial({ color }));
    const L = step * 2;
    this.helperGroup.add(axis([L, 0, 0], '#D0473B'), axis([0, L, 0], '#3E9A62'), axis([0, 0, L], '#3C78D8'));
    this.helperGroup.visible = this.showGrid !== false;
  }

  // ------------------------------------------------------------ content
  setBodies(list, bounds) {
    for (const b of this.bodies) { b.mesh.geometry.dispose(); b.lines.geometry.dispose(); }
    this.partGroup.clear();
    this.bodies = [];
    for (const data of list) {
      if (!data.vertices) continue;
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(data.vertices, 3));
      g.setAttribute('normal', new THREE.BufferAttribute(data.normals, 3));
      g.setIndex(new THREE.BufferAttribute(data.triangles, 1));
      const mat = new THREE.MeshStandardMaterial({ color: this.colors.part, metalness: 0.05, roughness: 0.72, side: THREE.DoubleSide,
        polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1, clippingPlanes: this.clip ? [this.clip] : [] });
      const mesh = new THREE.Mesh(g, mat);
      this.paint(mat, data.color);
      mesh.userData.body = data.name;
      const lg = new THREE.BufferGeometry();
      lg.setAttribute('position', new THREE.BufferAttribute(data.lines, 3));
      const lines = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: this.colors.edge, transparent: !!data.color, opacity: data.color ? 0.22 : 1, clippingPlanes: this.clip ? [this.clip] : [] }));
      lines.userData.body = data.name;
      this.partGroup.add(mesh, lines);
      this.bodies.push({ name: data.name, mesh, lines, data, hidden: false });
    }
    const first = !this.bounds;
    this.bounds = bounds;
    if (bounds) this.drawHelpers(Math.max(...bounds[1].map((v, i) => Math.abs(v - bounds[0][i])), 20));
    if (first && bounds) this.view('iso', false);
    this.render();
  }

  setHidden(name, hidden) {
    for (const b of this.bodies) if (b.name === name) { b.hidden = hidden; b.mesh.visible = b.lines.visible = !hidden; }
    this.render();
  }

  // sketches drawn in space: [{id, frame, entities, active, profiles}]
  setSketches(list) {
    this.sketchGroup.clear();
    for (const s of list || []) {
      const color = s.active ? this.colors.accent : this.colors.muted;
      const pts = [];
      const w = (p) => { const f = s.frame; return [f.origin[0] + p[0] * f.xDir[0] + p[1] * f.yDir[0], f.origin[1] + p[0] * f.xDir[1] + p[1] * f.yDir[1], f.origin[2] + p[0] * f.xDir[2] + p[1] * f.yDir[2]]; };
      const seg = (a, b) => pts.push(...w(a), ...w(b));
      const arc = (c, r, a0, a1) => { const n = Math.max(8, Math.ceil(Math.abs(a1 - a0) / 6)); for (let i = 0; i < n; i++) { const t0 = (a0 + (a1 - a0) * i / n) * Math.PI / 180, t1 = (a0 + (a1 - a0) * (i + 1) / n) * Math.PI / 180; seg([c[0] + r * Math.cos(t0), c[1] + r * Math.sin(t0)], [c[0] + r * Math.cos(t1), c[1] + r * Math.sin(t1)]); } };
      for (const p of s.profiles || []) { const poly = p.poly || []; for (let i = 0; i < poly.length; i++) seg(poly[i], poly[(i + 1) % poly.length]); }
      for (const e of s.entities || []) {
        if (e.type === 'line') seg(e.from, e.to);
        else if (e.type === 'circle') arc(e.center, e.radius, 0, 360);
        else if (e.type === 'arc') { let a1 = e.end; while (a1 <= e.start) a1 += 360; arc(e.center, e.radius, e.start, a1); }
        else if (e.type === 'point') { const d = (this.bounds ? 0.01 * this.size() : 0.5); seg([e.at[0] - d, e.at[1]], [e.at[0] + d, e.at[1]]); seg([e.at[0], e.at[1] - d], [e.at[0], e.at[1] + d]); }
      }
      if (!pts.length) continue;
      const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
      const line = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color, depthTest: !s.active, transparent: true, opacity: s.active ? 1 : 0.7 }));
      line.renderOrder = 2;
      this.sketchGroup.add(line);
    }
    this.render();
  }

  // highlighted edges / faces / points: [{kind, body, points}] (points: polyline of an edge, or triangles of a face)
  setMarks(marks) {
    this.markGroup.clear();
    for (const m of marks || []) {
      if (m.kind === 'point') {
        const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(m.point, 3));
        this.markGroup.add(new THREE.Points(g, new THREE.PointsMaterial({ color: this.colors.accent, size: 9, sizeAttenuation: false, depthTest: false })));
      } else if (m.kind === 'edge') {
        const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(m.points, 3));
        const l = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: this.colors.accent, depthTest: false }));
        l.renderOrder = 3;
        this.markGroup.add(l);
      } else if (m.kind === 'face') {
        const g = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(m.points, 3));
        this.markGroup.add(new THREE.Mesh(g, new THREE.MeshBasicMaterial({ color: this.colors.accent, transparent: true, opacity: 0.45, side: THREE.DoubleSide, depthTest: true, polygonOffset: true, polygonOffsetFactor: -2 })));
      }
    }
    this.render();
  }

  // the segments of one edge, and the triangles of one face, of a body (for highlighting)
  edgePoints(bodyName, edgeIndex) {
    const b = this.bodies.find((x) => x.name === bodyName);
    if (!b) return null;
    const grp = b.data.edges[edgeIndex];
    if (!grp) return null;
    return Array.from(b.data.lines.subarray(grp.start * 3, (grp.start + grp.count) * 3));
  }
  facePoints(bodyName, faceIndex) {
    const b = this.bodies.find((x) => x.name === bodyName);
    if (!b) return null;
    const grp = b.data.faces[faceIndex];
    if (!grp) return null;
    const out = [];
    const v = b.data.vertices, t = b.data.triangles;
    for (let i = grp.start; i < grp.start + grp.count; i++) out.push(v[t[i] * 3], v[t[i] * 3 + 1], v[t[i] * 3 + 2]);
    return out;
  }

  // ------------------------------------------------------------ section
  setSection(axis, at) {
    if (!axis) { this.clip = null; }
    else {
      const n = { X: [-1, 0, 0], Y: [0, -1, 0], Z: [0, 0, -1] }[axis];
      this.clip = new THREE.Plane(new THREE.Vector3(...n), at);
    }
    for (const b of this.bodies) { b.mesh.material.clippingPlanes = this.clip ? [this.clip] : []; b.lines.material.clippingPlanes = this.clip ? [this.clip] : []; b.mesh.material.needsUpdate = true; }
    this.render();
  }

  // ------------------------------------------------------------ camera
  size() {
    if (!this.bounds) return 100;
    return Math.max(1, Math.hypot(...this.bounds[1].map((v, i) => v - this.bounds[0][i])));
  }
  center() {
    if (!this.bounds) return new THREE.Vector3();
    return new THREE.Vector3(...this.bounds[0].map((v, i) => (v + this.bounds[1][i]) / 2));
  }

  view(name, animate = true) {
    const v = VIEWS[name] || VIEWS.iso;
    const dir = new THREE.Vector3(...v.dir).normalize();
    this.target.copy(this.center());
    const dist = this.size() / (2 * Math.tan(this.camera.fov * Math.PI / 360)) * 1.25 + 1;
    this.camera.up.set(...v.up);
    this.camera.position.copy(this.target).addScaledVector(dir, dist);
    this.camera.lookAt(this.target);
    this.updateLight();
    this.render();
    return animate;
  }

  fit() {
    const dir = this.camera.position.clone().sub(this.target).normalize();
    this.target.copy(this.center());
    const dist = this.size() / (2 * Math.tan(this.camera.fov * Math.PI / 360)) * 1.25 + 1;
    this.camera.position.copy(this.target).addScaledVector(dir, dist);
    this.render();
  }

  // look straight at a plane (sketching)
  lookAt(frame) {
    const n = new THREE.Vector3(...frame.normal);
    const o = new THREE.Vector3(...frame.origin);
    const dist = this.camera.position.distanceTo(this.target) || this.size() * 2;
    this.target.copy(o);
    this.camera.up.set(...frame.yDir);
    this.camera.position.copy(o).addScaledVector(n, dist);
    this.camera.lookAt(this.target);
    this.updateLight();
    this.render();
  }

  updateLight() {
    const d = this.camera.position.clone().sub(this.target);
    const right = new THREE.Vector3().crossVectors(d, this.camera.up).normalize();
    this.key.position.copy(this.camera.position).addScaledVector(this.camera.up, d.length() * 0.6).addScaledVector(right, -d.length() * 0.3);
    this.key.target.position.copy(this.target);
    this.key.target.updateMatrixWorld();
    this.fill.position.copy(this.target).addScaledVector(d, -1);
  }

  resize() {
    const w = Math.max(1, this.host.clientWidth), h = Math.max(1, this.host.clientHeight);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.render();
  }

  render() {
    if (this._frame) return;
    this._frame = requestAnimationFrame(() => {
      this._frame = 0;
      const d = this.camera.position.distanceTo(this.target);
      this.camera.near = Math.max(0.01, d / 1000);
      this.camera.far = d * 100 + this.size() * 10;
      this.camera.updateProjectionMatrix();
      this.renderer.render(this.scene, this.camera);
      if (this.hooks.rendered) this.hooks.rendered();
    });
  }

  // ------------------------------------------------------------ input
  bindInput() {
    const c = this.canvas;
    const pointers = new Map();
    let mode = '', last = null, moved = 0, pinch = null;
    c.addEventListener('contextmenu', (e) => e.preventDefault());
    // the pencil and fingers belong to this view (no scrolling, no handwriting field)
    for (const t of ['touchstart', 'touchmove']) c.addEventListener(t, (e) => e.preventDefault(), { passive: false });
    c.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'touch' && this.penDown) return;                              // the hand rests on the glass
      if (e.pointerType === 'pen') { this.penDown = true; pointers.clear(); mode = ''; pinch = null; }
      c.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      moved = 0;
      if (pointers.size === 1) { mode = e.button === 2 || e.shiftKey || e.button === 1 ? 'pan' : 'orbit'; last = { x: e.clientX, y: e.clientY }; }
      if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), m: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } }; mode = 'pinch'; }
    });
    c.addEventListener('pointermove', (e) => {
      if (!pointers.has(e.pointerId)) { if (this.hooks.hover) this.hooks.hover(e); return; }
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (mode === 'pinch' && pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y), m = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
        if (pinch.d > 0) this.zoom(pinch.d / d, m.x, m.y);
        this.pan(m.x - pinch.m.x, m.y - pinch.m.y);
        pinch = { d, m };
        moved += 10;
        return;
      }
      if (!last) return;
      const dx = e.clientX - last.x, dy = e.clientY - last.y;
      moved += Math.abs(dx) + Math.abs(dy);
      last = { x: e.clientX, y: e.clientY };
      if (moved < (e.pointerType === 'mouse' ? 3 : 8)) return;
      if (mode === 'pan') this.pan(dx, dy); else if (mode === 'orbit') this.orbit(dx, dy);
    });
    const up = (e) => {
      if (e.pointerType === 'pen') this.penDown = false;
      if (!pointers.delete(e.pointerId)) return;
      if (!pointers.size) {
        if (moved < (e.pointerType === 'mouse' ? 4 : 9) && e.type !== 'pointercancel' && mode !== 'pinch' && this.hooks.click) this.hooks.click(e);
        mode = ''; last = null; pinch = null;
      } else if (pointers.size === 1) { const p = [...pointers.values()][0]; last = { x: p.x, y: p.y }; mode = 'orbit'; moved = 10; }
    };
    c.addEventListener('pointerup', up);
    c.addEventListener('pointercancel', up);
    c.addEventListener('wheel', (e) => { e.preventDefault(); this.zoom(Math.pow(1.0015, e.deltaY * (e.deltaMode === 1 ? 30 : 1)), e.clientX, e.clientY); }, { passive: false });
    c.addEventListener('dblclick', (e) => { if (this.hooks.dblclick) this.hooks.dblclick(e); });
  }

  orbit(dx, dy) {
    const off = this.camera.position.clone().sub(this.target);
    const up = new THREE.Vector3(0, 0, 1);
    const qz = new THREE.Quaternion().setFromAxisAngle(up, -dx * 0.008);
    off.applyQuaternion(qz);
    this.camera.up.applyQuaternion(qz);
    const right = new THREE.Vector3().crossVectors(this.camera.up, off).normalize();
    const qx = new THREE.Quaternion().setFromAxisAngle(right, -dy * 0.008);
    const next = off.clone().applyQuaternion(qx);
    const nextUp = this.camera.up.clone().applyQuaternion(qx);
    if (nextUp.z > -0.2 || Math.abs(next.clone().normalize().z) < 0.999) { off.copy(next); this.camera.up.copy(nextUp); }
    this.camera.position.copy(this.target).add(off);
    this.camera.lookAt(this.target);
    this.updateLight();
    this.render();
  }

  pan(dx, dy) {
    const d = this.camera.position.distanceTo(this.target);
    const h = this.canvas.clientHeight || 1;
    const scale = 2 * d * Math.tan(this.camera.fov * Math.PI / 360) / h;
    const off = this.camera.position.clone().sub(this.target);
    const right = new THREE.Vector3().crossVectors(this.camera.up, off).normalize();
    const up = new THREE.Vector3().crossVectors(off, right).normalize();
    const move = right.multiplyScalar(-dx * scale).add(up.multiplyScalar(dy * scale));
    this.camera.position.add(move);
    this.target.add(move);
    this.render();
  }

  zoom(factor, cx, cy) {
    // towards the point under the pointer, on the plane through the target facing the camera
    const rect = this.canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(((cx - rect.left) / rect.width) * 2 - 1, -((cy - rect.top) / rect.height) * 2 + 1);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, this.camera);
    const view = this.target.clone().sub(this.camera.position).normalize();
    const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(view, this.target);
    const p = new THREE.Vector3();
    if (!ray.ray.intersectPlane(plane, p)) p.copy(this.target);
    const next = this.camera.position.distanceTo(this.target) * factor;
    if (next < this.size() * 0.002 || next > this.size() * 200) return;
    this.camera.position.sub(p).multiplyScalar(factor).add(p);
    this.target.sub(p).multiplyScalar(factor).add(p);
    this.render();
  }

  // ------------------------------------------------------------ picking
  // → {kind: 'edge' | 'face', body, index, point: [x, y, z], normal} or null
  pick(clientX, clientY, want = 'any') {
    const rect = this.canvas.getBoundingClientRect();
    const sx = clientX - rect.left, sy = clientY - rect.top;
    const ndc = new THREE.Vector2((sx / rect.width) * 2 - 1, -(sy / rect.height) * 2 + 1);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, this.camera);
    const visible = this.bodies.filter((b) => !b.hidden);
    const hits = ray.intersectObjects(visible.map((b) => b.mesh), false).filter((h) => !this.clip || this.clip.distanceToPoint(h.point) >= 0);
    const faceHit = hits[0];
    if (want !== 'face') {
      // the closest edge on screen, within 8 px, not hidden behind the face under the pointer
      let best = null;
      const project = (x, y, z) => { const v = new THREE.Vector3(x, y, z).project(this.camera); return [(v.x + 1) / 2 * rect.width, (1 - v.y) / 2 * rect.height, v.z]; };
      for (const b of visible) {
        const L = b.data.lines;
        if (!b.data.edges) continue;                          // 0.26: a shape model has no edges to pick
        for (let gi = 0; gi < b.data.edges.length; gi++) {
          const g = b.data.edges[gi];
          for (let i = g.start; i < g.start + g.count; i += 2) {
            const a = project(L[i * 3], L[i * 3 + 1], L[i * 3 + 2]), c = project(L[i * 3 + 3], L[i * 3 + 4], L[i * 3 + 5]);
            const dx = c[0] - a[0], dy = c[1] - a[1];
            const t = Math.max(0, Math.min(1, ((sx - a[0]) * dx + (sy - a[1]) * dy) / ((dx * dx + dy * dy) || 1)));
            const px = a[0] + t * dx, py = a[1] + t * dy;
            const dist = Math.hypot(sx - px, sy - py);
            if (dist > 8 || (best && dist >= best.dist)) continue;
            const w = [0, 1, 2].map((k) => L[i * 3 + k] + t * (L[i * 3 + 3 + k] - L[i * 3 + k]));
            if (faceHit) {
              const dEdge = this.camera.position.distanceTo(new THREE.Vector3(...w));
              if (dEdge > faceHit.distance + this.size() * 0.01) continue;
            }
            best = { kind: 'edge', body: b.name, index: gi, point: w, dist };
          }
        }
      }
      if (best) return best;
    }
    if (want === 'edge' || !faceHit) return null;
    const body = visible.find((b) => b.mesh === faceHit.object);
    const tri = faceHit.faceIndex * 3;
    const index = (body.data.faces || []).findIndex((g) => tri >= g.start && tri < g.start + g.count);
    const n = faceHit.face ? faceHit.face.normal.toArray() : [0, 0, 1];
    return { kind: 'face', body: body.name, index, point: faceHit.point.toArray(), normal: n };
  }

  // the point of a plane under the pointer (sketching)
  planePoint(clientX, clientY, frame) {
    const rect = this.canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ndc, this.camera);
    const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(new THREE.Vector3(...frame.normal), new THREE.Vector3(...frame.origin));
    const p = new THREE.Vector3();
    if (!ray.ray.intersectPlane(plane, p)) return null;
    const d = p.clone().sub(new THREE.Vector3(...frame.origin));
    return [d.dot(new THREE.Vector3(...frame.xDir)), d.dot(new THREE.Vector3(...frame.yDir))];
  }

  // screen position of a 3D point
  screen(p) {
    const rect = this.canvas.getBoundingClientRect();
    const v = new THREE.Vector3(...p).project(this.camera);
    return [(v.x + 1) / 2 * rect.width, (1 - v.y) / 2 * rect.height];
  }

  // ------------------------------------------------------------ pictures (for the start screen and for Mona)
  async snapshot(viewName, width = 640, height = 480) {
    const saved = { pos: this.camera.position.clone(), up: this.camera.up.clone(), target: this.target.clone(), aspect: this.camera.aspect };
    const grid = this.helperGroup.visible, sk = this.sketchGroup.visible, marks = this.markGroup.visible;
    this.helperGroup.visible = false; this.sketchGroup.visible = false; this.markGroup.visible = false;
    const size = new THREE.Vector2();
    this.renderer.getSize(size);
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.view(viewName, false);
    if (this._frame) { cancelAnimationFrame(this._frame); this._frame = 0; }
    const d = this.camera.position.distanceTo(this.target);
    this.camera.near = Math.max(0.01, d / 1000); this.camera.far = d * 100 + this.size() * 10; this.camera.updateProjectionMatrix();
    this.renderer.render(this.scene, this.camera);
    const blob = await new Promise((resolve) => this.canvas.toBlob(resolve, 'image/png'));
    this.helperGroup.visible = grid; this.sketchGroup.visible = sk; this.markGroup.visible = marks;
    this.renderer.setSize(size.x, size.y, false);
    this.camera.aspect = saved.aspect;
    this.camera.position.copy(saved.pos); this.camera.up.copy(saved.up); this.target.copy(saved.target);
    this.camera.lookAt(this.target);
    this.camera.updateProjectionMatrix();
    this.updateLight();
    this.render();
    return blob;
  }
}
