/*!
 * <cad-viewer>: embeddable 3D viewer for CAD parts and assemblies (glTF/GLB).
 * three.js is bundled; MIT notices are in THIRD_PARTY_LICENSES.txt.
 *
 * Attributes
 *   src          URL of the .glb to show
 *   label        name shown in the corner (default: the model's own name)
 *   background   CSS colour or "transparent" (default)
 *   controls     "on" (default) | "off"      toolbar
 *   panel        "closed" (default) | "open"  parts list
 *   view         "iso" (default) | "front" | "back" | "top" | "bottom" | "right" | "left"
 *   zoom         "auto" (default: wheel zooms after you click the model) | "on" | "off"
 *   auto-rotate  "off" (default) | "spin"
 *   edges        "on" (default) | "off"
 *   units        "mm" (default) | "in"
 *   explode      0..1 initial explode amount
 *   manual       present = don't fetch src; call el.load(urlOrArrayBuffer)
 *
 * Methods
 *   load(src)  setView(name)  fit()  explode(t)  section(axis|null, t)  xray(bool)
 *   edges(bool)  select(componentName|null)  isolate(partName|null)  screenshot()
 *
 * Events
 *   load    detail: { name, components, parts }
 *   select  detail: { name, part, file } or null
 */
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

const VIEWS = {
  iso: [1, 0.75, 1.15], front: [0, 0, 1], back: [0, 0, -1], top: [0, 1, 0.0001],
  bottom: [0, -1, 0.0001], right: [1, 0, 0], left: [-1, 0, 0],
};
const ICON = {
  parts: '<path d="M3 5h14M3 10h14M3 15h9"/>',
  explode: '<path d="M10 3v4M10 13v4M3 10h4M13 10h4M5 5l2.5 2.5M15 15l-2.5-2.5M15 5l-2.5 2.5M5 15l2.5-2.5"/>',
  section: '<path d="M4 16L16 4"/><path d="M4 4h6v6H4zM10 10h6v6h-6z" opacity=".5"/>',
  xray: '<circle cx="10" cy="10" r="6"/><path d="M10 4v12" opacity=".6"/>',
  edges: '<path d="M4 7l6-3 6 3v6l-6 3-6-3z"/><path d="M4 7l6 3 6-3M10 10v6"/>',
  views: '<path d="M10 3l6 3.5v7L10 17l-6-3.5v-7z"/><path d="M10 10l6-3.5M10 10v7M10 10L4 6.5" opacity=".6"/>',
  fit: '<path d="M3 7V3h4M17 7V3h-4M3 13v4h4M17 13v4h-4"/>',
  eye: '<path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z"/><circle cx="10" cy="10" r="2.3"/>',
  eyeOff: '<path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z" opacity=".35"/><path d="M3 17L17 3"/>',
  focus: '<circle cx="10" cy="10" r="3"/><path d="M10 2v3M10 15v3M2 10h3M15 10h3"/>',
};
const svg = (k) => `<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[k]}</svg>`;

const CSS = `
:host{display:block;position:relative;width:100%;aspect-ratio:16/10;min-height:260px;color:inherit;font-family:inherit;
  --cv-accent:#2f7df6;--cv-bar-bg:rgba(20,22,26,.78);--cv-bar-fg:#f3f4f6;--cv-panel-bg:rgba(255,255,255,.86);--cv-panel-fg:#1d2026;
  --cv-edge:#1b1e24;--cv-cap:#e4572e}
:host([hidden]){display:none}
*{box-sizing:border-box}
.wrap{position:absolute;inset:0;overflow:hidden;border-radius:inherit}
canvas{position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:pan-y;outline:none}
.status[hidden]{display:none}
.status{position:absolute;inset:0;display:grid;place-items:center;font-size:14px;opacity:.7;pointer-events:none;text-align:center;padding:20px}
.chip{position:absolute;top:12px;left:14px;max-width:calc(100% - 28px);font-size:13px;line-height:1.35;pointer-events:none}
.chip b{display:block;font-weight:600;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chip span{opacity:.62;pointer-events:auto;cursor:pointer}
.chip .sel{display:block;margin-top:2px;opacity:.9;color:var(--cv-accent);font-weight:500}
.hint{position:absolute;top:12px;right:14px;font-size:12px;opacity:.5;pointer-events:none;transition:opacity .6s;text-align:right}
.tip{position:absolute;pointer-events:none;font-size:12px;padding:4px 8px;border-radius:6px;background:var(--cv-bar-bg);color:var(--cv-bar-fg);
  white-space:nowrap;transform:translate(12px,12px);opacity:0;transition:opacity .12s}
.dock{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center;gap:6px;max-width:calc(100% - 16px)}
.bar,.sub{display:flex;gap:2px;padding:4px;border-radius:999px;background:var(--cv-bar-bg);color:var(--cv-bar-fg);
  -webkit-backdrop-filter:blur(10px);backdrop-filter:blur(10px);box-shadow:0 4px 18px rgba(0,0,0,.18),inset 0 0 0 1px rgba(255,255,255,.1)}
.sub{padding:4px 12px 4px 6px;align-items:center;font-size:12px}
.sub[hidden],.menu[hidden],.panel[hidden]{display:none}
button{font:inherit;color:inherit;background:transparent;border:0;cursor:pointer}
.bar button,.sub button{white-space:nowrap;display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:500;line-height:1;min-height:34px;min-width:36px;
  padding:0 10px;border-radius:999px;justify-content:center}
.bar button:hover,.sub button:hover{background:rgba(255,255,255,.12)}
.bar button[aria-pressed="true"],.sub button[aria-pressed="true"]{background:var(--cv-accent);color:#fff}
button:focus-visible,input:focus-visible{outline:2px solid var(--cv-accent);outline-offset:2px}
.bar .lbl{display:inline}
@container (max-width:560px){.bar .lbl{display:none}.hint{display:none}}
.bar button[hidden]{display:none}
.sub input[type=range]{width:min(220px,40vw);accent-color:var(--cv-accent);margin:0 6px}
.menu{position:absolute;bottom:52px;display:grid;grid-template-columns:repeat(4,auto);gap:2px;padding:4px;border-radius:14px;background:var(--cv-bar-bg);color:var(--cv-bar-fg)}
.menu button{font-size:12px;padding:8px 10px;border-radius:10px}
.menu button:hover{background:rgba(255,255,255,.12)}
.panel{position:absolute;top:56px;left:12px;bottom:64px;width:min(280px,calc(100% - 24px));display:flex;flex-direction:column;border-radius:14px;
  background:var(--cv-panel-bg);color:var(--cv-panel-fg);-webkit-backdrop-filter:blur(12px);backdrop-filter:blur(12px);
  box-shadow:0 6px 24px rgba(0,0,0,.16),inset 0 0 0 1px rgba(0,0,0,.06);font-size:13px;overflow:hidden}
.panel header{display:flex;justify-content:space-between;align-items:center;padding:10px 12px 6px;font-weight:600}
.panel header small{font-weight:400;opacity:.6}
.panel ul{list-style:none;margin:0;padding:0 6px 8px;overflow:auto;flex:1}
.panel li{display:flex;align-items:center;gap:8px;padding:5px 6px;border-radius:8px;cursor:pointer}
.panel li:hover{background:rgba(0,0,0,.05)}
.panel li[aria-selected="true"]{background:color-mix(in srgb,var(--cv-accent) 16%,transparent)}
.panel li.off .nm{opacity:.4}
.panel .sw{width:12px;height:12px;border-radius:3px;flex:none;box-shadow:inset 0 0 0 1px rgba(0,0,0,.15)}
.panel .nm{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panel .qty{opacity:.55;font-variant-numeric:tabular-nums}
.panel li button{display:inline-grid;place-items:center;width:26px;height:26px;border-radius:6px;opacity:.55}
.panel li button:hover{opacity:1;background:rgba(0,0,0,.07)}
.panel li button[aria-pressed="true"]{opacity:1;color:var(--cv-accent)}
:host([controls="off"]) .dock,:host([controls="off"]) .panel{display:none}
@media (prefers-reduced-motion:reduce){.hint,.tip{transition:none}}`;

const tmpV = new THREE.Vector3();

class CadViewer extends HTMLElement {
  static get observedAttributes() { return ['src', 'background', 'view', 'zoom', 'edges', 'label', 'units', 'panel', 'auto-rotate']; }

  constructor() {
    super();
    const root = this.attachShadow({ mode: 'open' });
    root.innerHTML = `<style>${CSS}</style><div class="wrap" part="stage" style="container-type:inline-size">
      <div class="status" part="status">Loading 3D model…</div>
      <div class="chip" part="label"></div>
      <div class="hint" part="hint">Drag to rotate · right-drag to pan<br>Click the model, then scroll to zoom</div>
      <div class="tip" part="tooltip"></div>
      <div class="panel" part="panel" hidden><header><span>Parts</span><small></small></header><ul role="listbox" aria-label="Parts"></ul></div>
      <div class="dock" part="controls">
        <div class="menu" hidden role="menu" aria-label="Standard views">
          ${['iso', 'front', 'top', 'right', 'back', 'bottom', 'left'].map((v) => `<button type="button" role="menuitem" data-view="${v}">${v[0].toUpperCase() + v.slice(1)}</button>`).join('')}
        </div>
        <div class="sub" data-for="explode" hidden><span>Explode</span><input type="range" min="0" max="1" step="0.01" value="0.6" aria-label="Explode amount"></div>
        <div class="sub" data-for="section" hidden>
          <button type="button" data-axis="x" aria-pressed="false">X</button><button type="button" data-axis="y" aria-pressed="false">Y</button><button type="button" data-axis="z" aria-pressed="true">Z</button>
          <input type="range" min="0" max="1" step="0.005" value="0.5" aria-label="Section position"><button type="button" data-flip aria-label="Flip section">⇄</button></div>
        <div class="bar" role="toolbar" aria-label="Viewer tools">
          <button type="button" data-a="parts" aria-pressed="false" title="Parts list">${svg('parts')}<span class="lbl">Parts</span></button>
          <button type="button" data-a="explode" aria-pressed="false" title="Explode (E)">${svg('explode')}<span class="lbl">Explode</span></button>
          <button type="button" data-a="section" aria-pressed="false" title="Section">${svg('section')}<span class="lbl">Section</span></button>
          <button type="button" data-a="xray" aria-pressed="false" title="X-ray">${svg('xray')}<span class="lbl">X-ray</span></button>
          <button type="button" data-a="edges" aria-pressed="true" title="Edges">${svg('edges')}<span class="lbl">Edges</span></button>
          <button type="button" data-a="views" aria-haspopup="menu" aria-expanded="false" title="Standard views">${svg('views')}<span class="lbl">Views</span></button>
          <button type="button" data-a="fit" title="Fit (F)">${svg('fit')}</button>
        </div>
      </div></div>`;
    const $ = (s) => root.querySelector(s);
    this._$ = $;
    this._wrap = $('.wrap'); this._status = $('.status'); this._chip = $('.chip'); this._hint = $('.hint'); this._tip = $('.tip');
    this._panel = $('.panel'); this._list = $('.panel ul'); this._menu = $('.menu');
    this._subEx = $('.sub[data-for=explode]'); this._subSec = $('.sub[data-for=section]');

    $('.bar').addEventListener('click', (e) => {
      const b = e.target.closest('button'); if (!b) return;
      const a = b.dataset.a;
      if (a === 'parts') this._togglePanel();
      if (a === 'explode') this.explode(this._explodeT > 0 ? 0 : +this._subEx.querySelector('input').value || 0.6);
      if (a === 'section') this.section(this._sec ? null : this._secAxis, this._secT);
      if (a === 'xray') this.xray(!this._xray);
      if (a === 'edges') this.edges(!this._edgesOn);
      if (a === 'views') { const open = this._menu.hidden; this._menu.hidden = !open; b.setAttribute('aria-expanded', String(open)); }
      if (a === 'fit') this.fit();
    });
    this._menu.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-view]'); if (!b) return;
      this.setView(b.dataset.view); this._menu.hidden = true; this._btn('views', null, false);
    });
    const exIn = this._subEx.querySelector('input');
    exIn.addEventListener('input', (e) => { this._dragging = true; this.explode(+e.target.value); });
    exIn.addEventListener('change', () => { this._dragging = false; this._frame(true); });
    this._subSec.addEventListener('click', (e) => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.axis) this.section(b.dataset.axis, this._secT);
      if (b.hasAttribute('data-flip')) { this._secFlip = !this._secFlip; this._applySection(); }
    });
    this._subSec.querySelector('input').addEventListener('input', (e) => this.section(this._secAxis, +e.target.value));
    this._list.addEventListener('click', (e) => this._onListClick(e));
    this._chip.addEventListener('click', (e) => { if (e.target.dataset.units) { this.setAttribute('units', this._units() === 'mm' ? 'in' : 'mm'); } });

    this._comps = []; this._groups = []; this._parts = new Map();
    this._explodeT = 0; this._explode = 0; this._xray = false; this._edgesOn = true;
    this._sec = false; this._secAxis = 'z'; this._secT = 0.5; this._secFlip = false;
    this._selected = null; this._hover = null; this._isolated = null;
    this._dirty = true; this._visible = false; this._engaged = false;
  }

  // ------------------------------------------------------------------ lifecycle
  connectedCallback() {
    this._reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    this._io = new IntersectionObserver((es) => {
      this._visible = es.some((e) => e.isIntersecting);
      if (this._visible) this._ensure();
      this._loop();
    }, { rootMargin: '200px' });
    this._io.observe(this);
    this._onVis = () => this._loop();
    document.addEventListener('visibilitychange', this._onVis);
  }

  disconnectedCallback() {
    this._io?.disconnect(); this._ro?.disconnect();
    document.removeEventListener('visibilitychange', this._onVis);
    if (this._renderer) {
      this._renderer.setAnimationLoop(null);
      this._disposeModel();
      this._renderer.dispose(); this._renderer.domElement.remove(); this._renderer = null; this._started = false;
    }
  }

  attributeChangedCallback(name, oldV, newV) {
    if (name === 'src' && this._started && newV && newV !== oldV && !this.hasAttribute('manual')) this._fetch(newV);
    if (!this._renderer) return;
    if (name === 'background') this._applyBg();
    if (name === 'view') this.setView(newV || 'iso');
    if (name === 'zoom') this._applyZoom();
    if (name === 'edges') this.edges(newV !== 'off');
    if (name === 'label' || name === 'units') this._updateChip();
    if (name === 'panel') this._togglePanel(newV === 'open');
    this._dirty = true;
  }

  // ------------------------------------------------------------------ public API
  async load(src) {
    this._status.textContent = 'Loading 3D model…'; this._status.hidden = false;
    const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
    const gltf = src instanceof ArrayBuffer
      ? await loader.parseAsync(src, '')
      : await loader.loadAsync(src, (p) => { if (p.total) this._status.textContent = `Loading 3D model… ${Math.round((100 * p.loaded) / p.total)}%`; });
    this._setup(gltf.scene);
  }

  setView(name = 'iso', animate = true) {
    this._view = VIEWS[name] ? name : 'iso';
    this._frame(animate, VIEWS[this._view]);
  }

  fit() { this._frame(true); }

  explode(t) {
    this._explodeT = Math.max(0, Math.min(1, +t || 0));
    this._btn('explode', this._explodeT > 0);
    this._subEx.hidden = !(this._explodeT > 0);
    if (this._explodeT > 0) this._subEx.querySelector('input').value = String(this._explodeT);
    if (this._model && !this._isolated && !this._dragging) this._frame(true, null, null, this._explodeT);
    this._dirty = true;
  }

  section(axis, t = 0.5) {
    this._sec = !!axis;
    if (axis) { this._secAxis = axis; this._secT = Math.max(0, Math.min(1, t)); }
    this._btn('section', this._sec);
    this._subSec.hidden = !this._sec;
    this._subSec.querySelectorAll('[data-axis]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.axis === this._secAxis)));
    this._subSec.querySelector('input').value = String(this._secT);
    this._applySection();
  }

  xray(on) { this._xray = !!on; this._btn('xray', this._xray); this._applyLook(); }

  edges(on) {
    this._edgesOn = !!on; this._btn('edges', this._edgesOn);
    for (const c of this._comps) for (const l of c.lines) l.visible = this._edgesOn;
    this._dirty = true;
  }

  select(name) {
    const c = typeof name === 'string' ? this._comps.find((x) => x.name === name) : name;
    this._selected = c || null;
    this._applyLook(); this._updateChip(); this._syncList();
    this.dispatchEvent(new CustomEvent('select', { detail: c ? { name: c.name, part: c.part, file: c.file } : null }));
  }

  isolate(part) {
    this._isolated = part && this._parts.has(part) ? part : null;
    this._applyLook(); this._syncList();
    if (this._isolated) this._frame(true, null, this._parts.get(this._isolated).comps);
    else this._frame(true);
  }

  screenshot(type = 'image/png') {
    if (!this._renderer) return null;
    this._renderer.render(this._scene, this._camera);
    return this._renderer.domElement.toDataURL(type);
  }

  // ------------------------------------------------------------------ setup
  _btn(a, on, expanded) {
    const b = this._$(`.bar [data-a="${a}"]`); if (!b) return;
    if (on !== null && on !== undefined) b.setAttribute('aria-pressed', String(on));
    if (expanded !== undefined) b.setAttribute('aria-expanded', String(expanded));
  }

  _units() { return this.getAttribute('units') === 'in' ? 'in' : 'mm'; }

  _ensure() {
    if (this._started) return; this._started = true;
    let r;
    try {
      r = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance', preserveDrawingBuffer: false });
    } catch (e) {
      this._status.textContent = 'This browser could not start 3D graphics (WebGL is off or unavailable).';
      this._$('.dock').style.display = 'none'; this._hint.style.display = 'none';
      this.dispatchEvent(new CustomEvent('error', { detail: { reason: 'webgl' } }));
      return;
    }
    this._renderer = r;
    r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
    r.localClippingEnabled = true;
    r.domElement.setAttribute('role', 'img'); r.domElement.tabIndex = 0;
    this._wrap.prepend(r.domElement);
    const scene = (this._scene = new THREE.Scene());
    const pm = new THREE.PMREMGenerator(r);
    scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture; pm.dispose();
    const key = new THREE.DirectionalLight(0xffffff, 1.1); key.position.set(0.5, 1, 0.8);
    this._key = key; scene.add(key); scene.add(key.target);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x6b6f76, 0.45));
    const cam = (this._camera = new THREE.PerspectiveCamera(30, 1, 0.001, 100));
    const c = (this._controls = new OrbitControls(cam, r.domElement));
    c.enableDamping = true; c.dampingFactor = 0.12; c.screenSpacePanning = true; c.zoomToCursor = true;
    c.addEventListener('start', () => { this._camGoal = null; this._hint.style.opacity = '0'; });
    c.addEventListener('change', () => { this._dirty = true; });
    this._applyZoom();
    const el = r.domElement;
    el.addEventListener('pointerdown', (e) => { this._down = [e.clientX, e.clientY]; this._engaged = true; this._applyZoom(); });
    el.addEventListener('pointerleave', () => { this._engaged = false; this._applyZoom(); this._setHover(null); });
    el.addEventListener('pointermove', (e) => this._onMove(e));
    el.addEventListener('pointerup', (e) => {
      if (!this._down || Math.hypot(e.clientX - this._down[0], e.clientY - this._down[1]) > 4) return;
      const hit = this._pick(e); this.select(hit && hit === this._selected ? null : hit);
    });
    el.addEventListener('dblclick', (e) => { const hit = this._pick(e); if (hit) this.isolate(this._isolated === hit.part ? null : hit.part); });
    el.addEventListener('keydown', (e) => this._onKey(e));
    this._ro = new ResizeObserver(() => this._resize()); this._ro.observe(this);
    this._applyBg(); this._resize();
    if (!this.hasAttribute('manual')) {
      const src = this.getAttribute('src');
      if (src) this._fetch(src); else this._status.textContent = 'No model: set the src attribute.';
    }
  }

  _fetch(src) {
    this.load(src).catch((e) => { this._status.hidden = false; this._status.textContent = 'The 3D model could not load.'; console.error(e); });
  }

  _applyZoom() {
    if (!this._controls) return;
    const mode = this.getAttribute('zoom') || 'auto';
    const on = mode === 'on' || (mode === 'auto' && this._engaged);
    this._controls.enableZoom = on;
    this._renderer.domElement.style.touchAction = on ? 'none' : 'pan-y';
  }

  _applyBg() {
    const bg = this.getAttribute('background') || 'transparent';
    this._wrap.style.background = bg === 'transparent' ? 'transparent' : bg;
  }

  _disposeModel() {
    if (!this._model) return;
    this._scene.remove(this._model);
    this._model.traverse((o) => { o.geometry?.dispose(); const m = o.material; (Array.isArray(m) ? m : [m]).forEach((x) => x?.dispose?.()); });
    this._model = null; this._comps = []; this._groups = []; this._parts = new Map();
  }

  _setup(model) {
    this._disposeModel();
    this._model = model; this._scene.add(model);
    model.updateMatrixWorld(true);
    const root = model.children.length === 1 && !model.children[0].isMesh ? model.children[0] : model;
    this._name = root.userData?.name || root.name || model.name || 'Model';
    const edgeColor = getComputedStyle(this).getPropertyValue('--cv-edge').trim() || '#1b1e24';
    const capColor = getComputedStyle(this).getPropertyValue('--cv-cap').trim() || '#e4572e';
    this._edgeMat = new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.6, depthWrite: false });
    this._capMat = new THREE.MeshBasicMaterial({ color: capColor, side: THREE.BackSide });

    // components: nodes tagged by the converter (extras.part), else every mesh
    const tagged = []; root.traverse((o) => { if (o.userData?.part) tagged.push(o); });
    const nodes = tagged.length ? tagged : (() => { const a = []; root.traverse((o) => { if (o.isMesh) a.push(o); }); return a; })();
    for (const node of nodes) {
      const comp = { name: node.userData?.name || node.name || 'Part', part: node.userData?.part || node.name || 'Part', file: node.userData?.file || '', node, meshes: [], lines: [], caps: [], mats: [] };
      node.traverse((o) => {
        if (o.isLineSegments || o.isLine) { o.material = this._edgeMat; o.renderOrder = 1; comp.lines.push(o); }
        else if (o.isMesh) {
          const m = o.material.clone();
          m.side = THREE.FrontSide; m.polygonOffset = true; m.polygonOffsetFactor = 1; m.polygonOffsetUnits = 1;
          m.userData.base = { color: m.color.clone(), opacity: m.opacity, transparent: m.transparent };
          o.material = m; comp.meshes.push(o); comp.mats.push(m);
          o.userData.comp = comp;
        }
      });
      for (const mesh of comp.meshes) {
        const cap = new THREE.Mesh(mesh.geometry, this._capMat); cap.visible = false; cap.raycast = () => {};
        mesh.add(cap); comp.caps.push(cap);
      }
      if (node.userData?.hidden) node.visible = false;
      this._comps.push(comp);
      if (!this._parts.has(comp.part)) this._parts.set(comp.part, { name: comp.part, comps: [], color: comp.mats[0]?.color.getHexString() || '999999' });
      this._parts.get(comp.part).comps.push(comp);
    }

    // explode groups: top-level children of the model root
    const box = new THREE.Box3().setFromObject(root);
    this._box = box; this._center = box.getCenter(new THREE.Vector3());
    const tops = root.children.filter((ch) => { let has = false; ch.traverse((o) => { if (o.isMesh) has = true; }); return has; });
    this._groups = (tops.length > 1 ? tops : []).map((node) => {
      const c = new THREE.Box3().setFromObject(node).getCenter(new THREE.Vector3());
      const dir = c.sub(this._center);
      const inv = new THREE.Matrix3().setFromMatrix4(node.parent.matrixWorld).invert();
      return { node, base: node.position.clone(), dir, inv, box: new THREE.Box3().setFromObject(node) };
    });
    this._$('.bar [data-a=explode]').hidden = this._groups.length < 2;
    this._$('.bar [data-a=parts]').hidden = this._comps.length < 2;

    // contact shadow
    const size = box.getSize(new THREE.Vector3());
    const cv = document.createElement('canvas'); cv.width = cv.height = 128;
    const g = cv.getContext('2d'); const grd = g.createRadialGradient(64, 64, 2, 64, 64, 64);
    grd.addColorStop(0, 'rgba(0,0,0,0.30)'); grd.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = grd; g.fillRect(0, 0, 128, 128);
    const sh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(cv), transparent: true, depthWrite: false }));
    sh.rotation.x = -Math.PI / 2; sh.scale.set(size.x * 1.6 + 1e-4, size.z * 1.6 + 1e-4, 1);
    sh.position.set(this._center.x, box.min.y - size.y * 0.002, this._center.z); sh.raycast = () => {};
    this._shadow = sh; this._scene.add(sh);
    this._key.position.copy(this._center).add(new THREE.Vector3(0.5, 1, 0.8).multiplyScalar(size.length() || 1));
    this._key.target.position.copy(this._center);

    this._renderer.domElement.setAttribute('aria-label', `3D model of ${this.getAttribute('label') || this._name}. ${this._comps.length} components.`);
    this._status.hidden = true;
    this._buildList(); this._updateChip();
    this.edges(this.getAttribute('edges') !== 'off');
    if (this.getAttribute('panel') === 'open') this._togglePanel(true);
    const ex = parseFloat(this.getAttribute('explode') || '0'); if (ex > 0 && this._groups.length > 1) { this.explode(ex); this._explode = ex; this._applyExplode(); }
    this._view = VIEWS[this.getAttribute('view')] ? this.getAttribute('view') : 'iso';
    this._frame(false, VIEWS[this._view]);
    this._dirty = true; this._loop();
    this.dispatchEvent(new CustomEvent('load', { detail: { name: this._name, components: this._comps.length, parts: this._parts.size } }));
  }

  // ------------------------------------------------------------------ looks
  _applyLook() {
    const sel = this._selected, iso = this._isolated, hov = this._hover;
    const accent = new THREE.Color(getComputedStyle(this).getPropertyValue('--cv-accent').trim() || '#2f7df6');
    for (const c of this._comps) {
      const ghost = this._xray || (iso && c.part !== iso);
      for (const m of c.mats) {
        const b = m.userData.base;
        m.transparent = ghost || b.transparent; m.opacity = ghost ? (iso && c.part !== iso ? 0.07 : 0.22) : b.opacity;
        m.depthWrite = !ghost;
        m.emissive?.copy(c === sel ? accent : c === hov ? accent : new THREE.Color(0));
        if (m.emissive) m.emissiveIntensity = c === sel ? 0.45 : c === hov ? 0.18 : 0;
        m.needsUpdate = true;
      }
      for (const l of c.lines) l.visible = this._edgesOn && !(iso && c.part !== iso);
    }
    this._edgeMat.opacity = this._xray ? 0.35 : 0.6;
    this._dirty = true;
  }

  _applySection() {
    if (!this._box) return;
    const axis = { x: 0, y: 1, z: 2 }[this._secAxis];
    const n = new THREE.Vector3().setComponent(axis, this._secFlip ? 1 : -1);
    const lo = this._box.min.getComponent(axis), hi = this._box.max.getComponent(axis);
    const at = lo + (hi - lo) * this._secT;
    const plane = (this._plane ||= new THREE.Plane());
    plane.set(n, -n.getComponent(axis) * at);
    const planes = this._sec ? [plane] : [];
    for (const c of this._comps) {
      for (const m of c.mats) { m.clippingPlanes = planes; m.needsUpdate = true; }
      for (const cap of c.caps) cap.visible = this._sec;
    }
    this._edgeMat.clippingPlanes = planes; this._capMat.clippingPlanes = planes;
    this._edgeMat.needsUpdate = this._capMat.needsUpdate = true;
    if (this._shadow) this._shadow.visible = !this._sec;
    this._dirty = true;
  }

  _applyExplode() {
    const k = this._explode * 1.25;
    for (const g of this._groups) {
      tmpV.copy(g.dir).multiplyScalar(k).applyMatrix3(g.inv);
      g.node.position.copy(g.base).add(tmpV);
    }
  }

  // ------------------------------------------------------------------ parts list
  _buildList() {
    const parts = [...this._parts.values()];
    this._$('.panel header small').textContent = `${this._comps.length} component${this._comps.length === 1 ? '' : 's'}`;
    this._list.innerHTML = parts.map((p, i) => `<li role="option" data-i="${i}" aria-selected="false" title="${esc(p.comps.map((c) => c.name).join(', '))}">
      <span class="sw" style="background:#${p.color}"></span><span class="nm">${esc(p.name)}</span>${p.comps.length > 1 ? `<span class="qty">×${p.comps.length}</span>` : ''}
      <button type="button" data-act="iso" aria-pressed="false" aria-label="Isolate ${esc(p.name)}">${svg('focus')}</button>
      <button type="button" data-act="vis" aria-pressed="false" aria-label="Hide ${esc(p.name)}">${svg('eye')}</button></li>`).join('');
    this._listParts = parts;
    this._syncList();
  }

  _syncList() {
    if (!this._listParts) return;
    this._list.querySelectorAll('li').forEach((li) => {
      const p = this._listParts[+li.dataset.i];
      const hidden = p.comps.every((c) => !c.node.visible);
      li.classList.toggle('off', hidden);
      li.setAttribute('aria-selected', String(!!this._selected && this._selected.part === p.name));
      li.querySelector('[data-act=iso]').setAttribute('aria-pressed', String(this._isolated === p.name));
      const vis = li.querySelector('[data-act=vis]'); vis.innerHTML = svg(hidden ? 'eyeOff' : 'eye');
      vis.setAttribute('aria-label', `${hidden ? 'Show' : 'Hide'} ${p.name}`);
    });
  }

  _onListClick(e) {
    const li = e.target.closest('li'); if (!li) return;
    const p = this._listParts[+li.dataset.i];
    const act = e.target.closest('button')?.dataset.act;
    if (act === 'vis') { const show = p.comps.every((c) => !c.node.visible); p.comps.forEach((c) => { c.node.visible = show; }); this._syncList(); this._dirty = true; return; }
    if (act === 'iso') { this.isolate(this._isolated === p.name ? null : p.name); return; }
    this.select(this._selected && this._selected.part === p.name ? null : p.comps[0]);
  }

  _togglePanel(force) {
    const open = force === undefined ? this._panel.hidden : !!force;
    this._panel.hidden = !open; this._btn('parts', open);
  }

  _updateChip() {
    if (!this._box) return;
    const s = this._box.getSize(new THREE.Vector3()).multiplyScalar(1000);
    const u = this._units();
    const f = (v) => (u === 'in' ? (v / 25.4).toFixed(v / 25.4 < 10 ? 2 : 1) : v.toFixed(v < 100 ? 1 : 0));
    const sel = this._selected ? `<span class="sel">${esc(this._selected.name)}${this._selected.file ? ` · ${esc(this._selected.file)}` : ''}</span>` : '';
    this._chip.innerHTML = `<b>${esc(this.getAttribute('label') || this._name)}</b><span data-units title="Switch units">${f(s.x)} × ${f(s.y)} × ${f(s.z)} ${u}</span>${sel}`;
  }

  // ------------------------------------------------------------------ picking
  _pick(e) {
    if (!this._model) return null;
    const r = this._renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    const ray = (this._ray ||= new THREE.Raycaster());
    ray.setFromCamera(ndc, this._camera);
    const meshes = []; for (const c of this._comps) if (c.node.visible && !(this._isolated && c.part !== this._isolated)) meshes.push(...c.meshes);
    for (const h of ray.intersectObjects(meshes, false)) {
      if (this._sec && this._plane.distanceToPoint(h.point) < 0) continue;
      return h.object.userData.comp || null;
    }
    return null;
  }

  _onMove(e) {
    if (e.buttons || e.pointerType === 'touch') return;
    this._lastMove = e;
    if (this._movePending) return; this._movePending = true;
    requestAnimationFrame(() => {
      this._movePending = false; const ev = this._lastMove; const hit = this._pick(ev);
      this._setHover(hit);
      if (hit) {
        const r = this._wrap.getBoundingClientRect();
        this._tip.textContent = hit.name; this._tip.style.left = `${ev.clientX - r.left}px`; this._tip.style.top = `${ev.clientY - r.top}px`; this._tip.style.opacity = '1';
      }
    });
  }

  _setHover(c) {
    if (!c) this._tip.style.opacity = '0';
    if (c === this._hover) return;
    this._hover = c; this._renderer.domElement.style.cursor = c ? 'pointer' : '';
    this._applyLook();
  }

  _onKey(e) {
    const k = e.key.toLowerCase();
    if (k === 'f') this.fit();
    else if (k === 'e' && this._groups.length > 1) this.explode(this._explodeT ? 0 : 0.6);
    else if (k === 'escape') { this.select(null); if (this._isolated) this.isolate(null); }
    else if ('1234567'.includes(k) && k) this.setView(['iso', 'front', 'top', 'right', 'back', 'bottom', 'left'][+k - 1]);
    else return;
    e.preventDefault();
  }

  // ------------------------------------------------------------------ camera
  _resize() {
    if (!this._renderer) return;
    const w = this.clientWidth || 1, h = this.clientHeight || 1;
    this._renderer.setSize(w, h, false);
    this._camera.aspect = w / h; this._camera.updateProjectionMatrix();
    this._dirty = true;
  }

  _frame(animate, dirArr, comps, explodeAt) {
    if (!this._model) return;
    const box = new THREE.Box3();
    if (!comps && this._groups.length) {
      // frame the extent the parts will have at the target explode amount, not where they are mid-tween
      const k = (explodeAt ?? this._explodeT) * 1.25;
      for (const g of this._groups) if (g.node.visible) box.union(g.box.clone().translate(tmpV.copy(g.dir).multiplyScalar(k)));
    } else for (const c of comps || this._comps) if (c.node.visible) box.expandByObject(c.node);
    if (box.isEmpty()) box.copy(this._box);
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    const cam = this._camera;
    const d = dirArr ? new THREE.Vector3(...dirArr).normalize() : cam.position.clone().sub(this._controls.target).normalize();
    const vf = (cam.fov * Math.PI) / 360, hf = Math.atan(Math.tan(vf) * cam.aspect);
    const dist = (sphere.radius / Math.sin(Math.min(vf, hf))) * 1.08;
    const target = sphere.center.clone(); const pos = target.clone().addScaledVector(d, dist);
    cam.near = Math.max(dist / 1000, 1e-5); cam.far = dist * 20 + sphere.radius * 4; cam.updateProjectionMatrix();
    this._controls.minDistance = sphere.radius * 0.05; this._controls.maxDistance = dist * 6;
    if (animate && !this._reduce) this._camGoal = { pos, target };
    else { this._camGoal = null; cam.position.copy(pos); this._controls.target.copy(target); this._controls.update(); }
    this._dirty = true;
  }

  // ------------------------------------------------------------------ loop
  _loop() {
    if (!this._renderer) return;
    const run = this._visible && document.visibilityState === 'visible';
    this._renderer.setAnimationLoop(run ? (t) => this._tick(t) : null);
  }

  _tick(now) {
    const dt = Math.min(0.05, (now - (this._last || now)) / 1000); this._last = now;
    const c = this._controls, cam = this._camera;
    if (Math.abs(this._explodeT - this._explode) > 1e-4) {
      this._explode = this._reduce ? this._explodeT : this._explode + (this._explodeT - this._explode) * Math.min(1, dt * 6);
      if (Math.abs(this._explodeT - this._explode) <= 1e-4) this._explode = this._explodeT;
      this._applyExplode(); this._dirty = true;
    }
    if (this._camGoal) {
      const k = Math.min(1, dt * 5);
      cam.position.lerp(this._camGoal.pos, k); c.target.lerp(this._camGoal.target, k);
      if (cam.position.distanceTo(this._camGoal.pos) < 1e-5 * (1 + cam.position.length())) this._camGoal = null;
      this._dirty = true;
    }
    const spin = this.getAttribute('auto-rotate') === 'spin' && !this._reduce;
    c.autoRotate = spin; c.autoRotateSpeed = 0.8;
    if (c.update() || spin) this._dirty = true;
    if (!this._dirty) return;
    this._dirty = false;
    this._renderer.render(this._scene, cam);
  }
}

function esc(s) { return String(s).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch])); }

if (!customElements.get('cad-viewer')) customElements.define('cad-viewer', CadViewer);
export { CadViewer };
