/* «Код Вселенной»: the engine — one renderer, six levels of scale drawn one over another, each with the camera at
 * its own origin (no jitter at any distance), the camera that flies between them, the clock, picking, labels.
 */
import * as THREE from 'three';
import {EffectComposer} from 'three/addons/postprocessing/EffectComposer.js';
import {Pass} from 'three/addons/postprocessing/Pass.js';
import {UnrealBloomPass} from 'three/addons/postprocessing/UnrealBloomPass.js';
import {OutputPass} from 'three/addons/postprocessing/OutputPass.js';
import {core, SUN_GALACTIC} from './level.js';
import {EarthLevel} from './earth.js';
import {SolarLevel} from './solar.js';
import {StarsLevel} from './stars.js';
import {GalaxyLevel} from './galaxy.js';
import {LocalLevel} from './local.js';
import {WebLevel} from './web.js';
import {Vicinity} from './near.js';

const UNIT = core.UNIT;
const LIT_KINDS = ['planet', 'dwarf', 'moon', 'asteroid', 'comet'];
const OPEN_KINDS = ['galaxy', 'universe', 'supercluster', 'cluster', 'void', 'wall', 'centre'];
// The Sun in the Galaxy level (thousands of light-years from the centre).
const SUN_IN_GALAXY = sceneOf(core.galToEq(SUN_GALACTIC.map((v) => v / 1000)));
const tmp = new THREE.Vector3();
const tmp2 = new THREE.Vector3();

class LevelsPass extends Pass {
    constructor(engine) {
        super();
        this.engine = engine;
        this.needsSwap = false;
    }

    render(renderer, writeBuffer, readBuffer) {
        renderer.setRenderTarget(this.renderToScreen ? null : readBuffer);
        this.engine.drawLevels();
    }
}

export class Engine {
    /**
     * opts: {base (url of data and textures, ends with /), version, strings, onSelect(object), onLevel(n),
     *        onTime(t), onFrame(), tier ('auto'|'low'|'medium'|'high')}
     */
    constructor(container, opts) {
        this.container = container;
        this.opts = opts;
        this.canvas = document.createElement('canvas');
        this.canvas.className = 'cz-canvas';
        container.appendChild(this.canvas);
        this.labelsBox = document.createElement('div');
        this.labelsBox.className = 'cz-labels';
        container.appendChild(this.labelsBox);
        this.cache = {};
        this.textures = {};
        const saved = opts.tier && opts.tier !== 'auto' ? opts.tier : null;
        this.tierFixed = !!saved;
        this.tier = saved || core.guessTier({
            mobile: matchMedia('(pointer: coarse)').matches, cores: navigator.hardwareConcurrency,
            memory: navigator.deviceMemory, webgl2: true
        });
        this.renderer = new THREE.WebGLRenderer({
            canvas: this.canvas, antialias: this.tier !== 'low', logarithmicDepthBuffer: true,
            powerPreference: 'high-performance', alpha: false, stencil: false
        });
        this.renderer.autoClear = false;
        this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
        this.renderer.toneMappingExposure = 1.0;
        this.renderer.outputColorSpace = THREE.SRGBColorSpace;
        this.renderer.setClearColor(0x000000, 1);
        this.camera = new THREE.PerspectiveCamera(50, 1, 1e-6, 1e12);
        this.camera.position.set(0, 0, 0);

        this.levels = [null];
        [EarthLevel, SolarLevel, StarsLevel, GalaxyLevel, LocalLevel, WebLevel].forEach((L, i) => {
            this.levels.push(new L(this, i + 1));
        });

        this.vicinity = new Vicinity(this);

        // The camera: around the focus, at 10^logD metres, from the direction dir (unit, scene axes).
        this.logD = 7.6;
        this.goalLog = this.logD;
        this.dir = new THREE.Vector3(0.35, 0.25, 1).normalize();
        this.up = new THREE.Vector3(0, 1, 0);
        this.focus = null;          // {object} or {level, pos: Vector3} (a free point)
        this.flight = null;
        this.follow = true;
        this.spin = {x: 0, y: 0};
        this.zoomedOut = false;

        this.now = Date.now();
        this.t = this.now;
        this.rate = 1;
        this.playing = true;
        this.weights = [0, 0, 0, 0, 0, 0, 0];
        this.local = [0, 0, 0, 0, 0, 0, 0];
        this.active = 1;
        this.frameNo = 0;
        this.awake = false;
        this.lastTime = 0;
        this.selected = null;
        this.highlights = [];
        this.labelPool = [];
        this.labelsOn = true;
        // On a phone the card covers the lower part of the screen: the picture moves up by half of it.
        this.shiftY = 0;
        this.shiftGoal = 0;
        this.bench = null;
        this.listeners = [];

        this.setupComposer();
        this.resize();
        this.bindInput();
        window.addEventListener('resize', () => { this.resize(); this.wake(); });
        document.addEventListener('visibilitychange', () => { if (!document.hidden) this.wake(); });
    }

    // ---------------------------------------------------------------- loading

    url(name) {
        return this.opts.base + name + (this.opts.version ? '?v=' + this.opts.version : '');
    }

    /** JSON or binary data of the game; null when the file is not there. */
    data(name) {
        if (!this.cache[name]) {
            this.cache[name] = fetch(this.url('data/' + name)).then((r) => {
                if (!r.ok) return null;
                return name.endsWith('.bin') ? r.arrayBuffer() : r.json();
            }).catch(() => null);
        }
        return this.cache[name];
    }

    /** A texture of tex/; while loading (or when absent) a 2×1 texture of the fallback colour. */
    texture(name, fallback, linear) {
        if (this.textures[name]) return this.textures[name];
        const canvas = document.createElement('canvas');
        canvas.width = 2;
        canvas.height = 1;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = fallback || '#808080';
        ctx.fillRect(0, 0, 2, 1);
        const tex = new THREE.CanvasTexture(canvas);
        tex.wrapS = THREE.RepeatWrapping;  // maps go round the sphere; clouds drift past the seam
        if (!linear) tex.colorSpace = THREE.SRGBColorSpace;
        this.textures[name] = tex;
        const img = new Image();
        img.decoding = 'async';
        img.onload = () => {
            tex.image = img;
            tex.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
            tex.generateMipmaps = true;
            tex.minFilter = THREE.LinearMipmapLinearFilter;
            tex.needsUpdate = true;
            tex.userData.loaded = true;
            this.wake();
        };
        img.src = this.url('tex/' + name + '.webp');
        return tex;
    }

    levelLoaded() {
        this.rebuildIndex();
        this.wake();
    }

    rebuildIndex() {
        this.index = [];
        for (let i = 1; i <= 6; i++) this.index.push(...this.levels[i].objects);
        this.emit('index');
    }

    on(name, fn) { this.listeners.push([name, fn]); }

    emit(name, value) {
        this.listeners.forEach((l) => { if (l[0] === name) l[1](value); });
    }

    // ---------------------------------------------------------------- quality

    setupComposer() {
        const t = core.TIERS[this.tier];
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, t.ratio));
        if (this.composer) {
            this.composer.dispose();
            this.composer = null;
        }
        if (t.bloom) {
            this.composer = new EffectComposer(this.renderer);
            this.composer.addPass(new LevelsPass(this));
            this.bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), 0.85, 0.55, 0.82);
            this.composer.addPass(this.bloom);
            this.composer.addPass(new OutputPass());
        }
        this.resize();
    }

    setTier(tier, fixed) {
        if (!core.TIERS[tier]) return;
        if (fixed !== undefined) this.tierFixed = fixed;
        if (tier === this.tier) return;
        this.tier = tier;
        this.setupComposer();
        for (let i = 1; i <= 6; i++) if (this.levels[i].setTier) this.levels[i].setTier(tier);
        this.emit('tier', tier);
        this.wake();
    }

    /** A few seconds of continuous frames to see what the computer can do (after the loading, see the loop). */
    benchmark() {
        if (this.tierFixed) return;
        this.bench = {start: 0, warm: 0, times: []};
        this.wake();
    }

    resize() {
        const w = this.container.clientWidth || 1, h = this.container.clientHeight || 1;
        this.width = w;
        this.height = h;
        this.renderer.setSize(w, h, false);
        this.canvas.style.width = w + 'px';
        this.canvas.style.height = h + 'px';
        this.camera.aspect = w / h;
        this.camera.updateProjectionMatrix();
        if (this.composer) this.composer.setSize(w, h);
    }

    // ---------------------------------------------------------------- the chain of levels

    /** Where level k's origin lies in level k+1 (scene units of k+1). */
    anchor(k, out) {
        out.set(0, 0, 0);
        if (k === 1) this.levels[2].earthPos(out);
        else if (k === 3) out.copy(SUN_IN_GALAXY);
        return out;
    }

    /** A position in level `from` → the same point in level `to`. */
    convert(pos, from, to, out) {
        out.copy(pos);
        const a = new THREE.Vector3();
        let k = from;
        while (k < to) {
            out.multiplyScalar(UNIT[k] / UNIT[k + 1]).add(this.anchor(k, a));
            k++;
        }
        while (k > to) {
            out.sub(this.anchor(k - 1, a)).multiplyScalar(UNIT[k] / UNIT[k - 1]);
            k--;
        }
        return out;
    }

    focusLevel() {
        if (!this.focus) return 1;
        return this.focus.object ? this.focus.object.level : this.focus.level;
    }

    focusPos(out) {
        if (!this.focus) return out.set(0, 0, 0);
        if (this.focus.object) return this.focus.object.pos(out);
        return out.copy(this.focus.pos);
    }

    focusRadius() {
        return this.focus && this.focus.object ? this.focus.object.radius || 0 : 0;
    }

    /** The camera position in level j (scene units). */
    cameraIn(j, out) {
        const f = this.focusLevel();
        const p = this.focusPos(new THREE.Vector3());
        p.addScaledVector(this.dir, Math.pow(10, this.logD) / UNIT[f]);
        return this.convert(p, f, j, out);
    }

    // ---------------------------------------------------------------- clock

    date() {
        const lo = Date.UTC(-2999, 0, 1), hi = Date.UTC(2999, 11, 31);
        return new Date(Math.min(hi, Math.max(lo, this.t)));
    }

    setTime(t) {
        this.t = t;
        this.emit('time', t);
        this.wake();
    }

    setRate(rate) {
        this.rate = rate;
        this.playing = rate !== 0;
        this.emit('rate', rate);
        this.wake();
    }

    /** Animates the clock from its time to `to` in `seconds` (programs: wait, set_date). */
    animateTime(to, seconds) {
        return new Promise((resolve) => {
            this.timeAnim = {from: this.t, to: to, start: performance.now(), ms: Math.max(1, seconds * 1000),
                             done: resolve};
            this.wake();
        });
    }

    // ---------------------------------------------------------------- camera

    select(object) {
        if (object && object.redirect) object = object.redirect() || object;
        this.selected = object;
        this.emit('select', object);
        this.wake();
    }

    /** The distance (log10 m) the camera keeps to an object when it flies to it. */
    viewLog(object) {
        // A galaxy is wide: on a narrow (phone) screen the camera stands farther so that it fits across.
        const narrow = Math.min(2.2, Math.max(1, 1.1 / (this.camera.aspect || 1)));
        if (object.view) return object.view + (object.wide ? Math.log10(narrow) : 0);
        if (object.radius > 0) return Math.log10(object.radius * (object.kind === 'galaxy' ? 2.6 * narrow : 4.2));
        if (object.kind === 'star') return 12.6;
        return core.HOME_LOG[object.level] - 1;
    }

    flyTo(object, opts) {
        opts = opts || {};
        if (object && object.redirect) object = object.redirect() || object;
        if (!object) return Promise.resolve();
        const common = Math.max(this.focusLevel(), object.level);
        const from = this.convert(this.focusPos(new THREE.Vector3()), this.focusLevel(), common, new THREE.Vector3());
        const to = this.convert(object.pos(new THREE.Vector3()), object.level, common, new THREE.Vector3());
        const sep = from.distanceTo(to) * UNIT[common];
        let toLog = opts.log !== undefined ? opts.log : this.viewLog(object);
        // An object with stops on the way in (Sgr A*: the bulge, the cluster, the orbits of the stars, the hole):
        // flying to it again from where it already stands takes the camera to the next stop.
        if (opts.log === undefined && object.stops && this.focus && this.focus.object === object && !this.flight) {
            // The first stop is the object's own view (farther on a phone); after the deepest the camera stays.
            const stops = object.stops.map((l, i) => i ? l : this.viewLog(object));
            const next = stops.find((l) => l < this.logD - 0.25);
            toLog = Math.max(next !== undefined ? next : this.logD, this.minLog() + 0.05);
        }
        const sepLog = sep > 0 ? Math.log10(sep) : -Infinity;
        const seconds = opts.seconds !== undefined ? opts.seconds : core.flightSeconds(this.logD, toLog, sepLog);
        if (!opts.dir && LIT_KINDS.indexOf(object.kind) >= 0 && object.level <= 2 && sepLog > toLog) {
            opts.dir = this.litSide(object);
        }
        if (!opts.dir && object.face && sepLog > toLog) opts.dir = this.faceSide(object);
        return new Promise((resolve) => {
            this.flight = {
                common: common, from: from, object: object, fromLog: this.logD, toLog: toLog, sepLog: sepLog,
                start: performance.now(), ms: Math.max(1, seconds * 1000), done: resolve,
                fromDir: this.dir.clone(), toDir: opts.dir ? opts.dir.clone().normalize() : null
            };
            this.focus = {level: common, pos: from.clone()};
            this.goalLog = toLog;
            this.wake();
        });
    }

    /** A direction to look at a planet or a moon from, mostly from its day side, kept on the current side. */
    litSide(object) {
        const pos = object.pos(new THREE.Vector3());
        const sun = this.convert(new THREE.Vector3(), 2, object.level, new THREE.Vector3()).sub(pos);
        if (sun.lengthSq() === 0) return null;
        sun.normalize();
        const side = this.dir.clone().addScaledVector(sun, -this.dir.dot(sun));
        if (side.lengthSq() < 1e-6) side.copy(this.up).addScaledVector(sun, -this.up.dot(sun));
        return sun.multiplyScalar(0.8).add(side.normalize().multiplyScalar(0.6)).normalize();
    }

    /** A direction to see a far galaxy from: about as from the Earth, a little to the current side. */
    faceSide(object) {
        const face = object.face(new THREE.Vector3());
        const side = this.dir.clone().addScaledVector(face, -this.dir.dot(face));
        if (side.lengthSq() < 1e-6) side.copy(this.up).addScaledVector(face, -this.up.dot(face));
        return face.multiplyScalar(0.94).add(side.normalize().multiplyScalar(0.34)).normalize();
    }

    /** Puts the camera on an object at once. */
    jumpTo(object, log) {
        this.flight = null;
        this.focus = {object: object};
        this.logD = this.goalLog = log !== undefined ? log : this.viewLog(object);
        this.wake();
    }

    zoomToLevel(level) {
        const centre = this.centreOf(level);
        if (centre && level > this.focusLevel()) return this.flyTo(centre, {log: this.homeLog(level), dir: this.homeDir(level)});
        this.goalLog = core.HOME_LOG[level];
        this.wake();
        return Promise.resolve();
    }

    /** The distance of a level's first look; on a narrow (portrait) screen the Local Group needs a step back to
     * keep Andromeda and the Milky Way side by side in the picture. */
    homeLog(level) {
        const aspect = this.width / this.height;
        return core.HOME_LOG[level] + (level === 5 && aspect < 1 ? Math.log10(1 / aspect) : 0);
    }

    /** Where the camera looks from when a level opens: the Galaxy from above the Sun's side, Andromeda past it. */
    homeDir(level) {
        const north = sceneOf(core.galToEq([0, 0, 1]));
        if (level === 4) return north.multiplyScalar(0.75).add(SUN_IN_GALAXY.clone().normalize().multiplyScalar(0.65)).normalize();
        if (level === 5) {
            const m31 = this.find('Галактика Андромеды') || this.find('Andromeda Galaxy');
            if (!m31) return null;
            // From above and behind the Milky Way, a little aside: the line to Andromeda runs up the screen.
            const u = m31.pos(new THREE.Vector3()).normalize();
            const side = new THREE.Vector3().crossVectors(north, u).normalize();
            return north.multiplyScalar(0.55).addScaledVector(side, 0.55).addScaledVector(u, -0.6).normalize();
        }
        return null;
    }

    /** The object the camera turns around when a level is entered from inside. */
    centreOf(level) {
        const ids = [null, 'earth', 'sun', 'sun-star', 'sgr-a', 'local-group', 'milky-way-web'];
        return this.index && this.index.find((o) => o.id === ids[level]);
    }

    minLog() {
        // Into a galaxy, a cluster or the observable Universe the camera may go; a body or a horizon stops it.
        const o = this.focus && this.focus.object;
        if (o && OPEN_KINDS.indexOf(o.kind) >= 0) return o.core ? Math.log10(o.core) : core.MIN_LOG;
        const r = this.focusRadius();
        return r > 0 ? Math.log10(r * 1.08) : core.MIN_LOG;
    }

    zoom(delta) {
        if (this.theatre) {
            this.theatre.userZoom = true;
            this.goalLog = this.theatre.clampLog(this.goalLog + delta);
            this.wake();
            return;
        }
        this.goalLog = core.clampLog(Math.max(this.minLog(), this.goalLog + delta));
        if (delta > 0) this.zoomedOut = true;
        this.wake();
    }

    rotate(dx, dy) {
        const up = this.up;
        const q = new THREE.Quaternion().setFromAxisAngle(up, -dx);
        this.dir.applyQuaternion(q);
        const right = tmp.crossVectors(up, this.dir).normalize();
        const angle = this.dir.angleTo(up);
        const next = Math.min(Math.PI - 0.03, Math.max(0.03, angle + dy));
        const q2 = new THREE.Quaternion().setFromAxisAngle(right, next - angle);
        this.dir.applyQuaternion(q2).normalize();
        this.wake();
    }

    pan(dx, dy) {
        if (this.theatre) return;
        const f = this.focusLevel();
        const pos = this.focusPos(new THREE.Vector3());
        const scale = Math.pow(10, this.logD) / UNIT[f] * 1.2 / this.height;
        const right = tmp.crossVectors(this.up, this.dir).normalize();
        const upv = tmp2.crossVectors(this.dir, right).normalize();
        pos.addScaledVector(right, -dx * scale).addScaledVector(upv, dy * scale);
        this.flight = null;
        this.focus = {level: f, pos: pos};
        this.wake();
    }

    // ---------------------------------------------------------------- input

    bindInput() {
        const c = this.canvas;
        const pointers = new Map();
        let start = null, pinch = null, lastTap = 0, moved = false;
        c.style.touchAction = 'none';
        c.addEventListener('pointerdown', (e) => {
            c.setPointerCapture(e.pointerId);
            pointers.set(e.pointerId, {x: e.clientX, y: e.clientY});
            if (pointers.size === 1) {
                start = {x: e.clientX, y: e.clientY, time: performance.now(), shift: e.shiftKey || e.button === 2};
                moved = false;
                this.spin.x = this.spin.y = 0;
            }
            if (pointers.size === 2) pinch = this.pinchState(pointers);
        });
        c.addEventListener('pointermove', (e) => {
            if (!pointers.has(e.pointerId)) return;
            const p = pointers.get(e.pointerId);
            const dx = e.clientX - p.x, dy = e.clientY - p.y;
            p.x = e.clientX;
            p.y = e.clientY;
            if (pointers.size === 2 && pinch) {
                const now = this.pinchState(pointers);
                if (now.d > 0 && pinch.d > 0) this.zoom(-Math.log10(now.d / pinch.d));
                // The fingers of a pinch always drift a little: that drift must not tear the camera off the object
                // it flies to (Sgr A* could never be reached). Only a deliberate two-finger drag moves it.
                now.drift = (pinch.drift || 0) + Math.hypot(now.x - pinch.x, now.y - pinch.y);
                now.zoomed = (pinch.zoomed || 0) + Math.abs(Math.log10((now.d || 1) / (pinch.d || 1)));
                if (now.drift > 40 && now.drift > now.zoomed * 400) this.pan(now.x - pinch.x, now.y - pinch.y);
                pinch = now;
                moved = true;
                return;
            }
            if (!start) return;
            if (Math.abs(e.clientX - start.x) + Math.abs(e.clientY - start.y) > 6) moved = true;
            if (!moved) return;
            if (start.shift) this.pan(dx, dy);
            else {
                const k = 3.2 / this.height;
                this.rotate(dx * k, -dy * k);
                this.spin.x = dx * k;
                this.spin.y = -dy * k;
            }
        });
        const end = (e) => {
            if (!pointers.has(e.pointerId)) return;
            pointers.delete(e.pointerId);
            if (pointers.size < 2) pinch = null;
            if (pointers.size === 0 && start) {
                const quick = performance.now() - start.time < 450;
                if (!moved && quick) {
                    const rect = c.getBoundingClientRect();
                    const hit = this.pick(e.clientX - rect.left, e.clientY - rect.top);
                    const now = performance.now();
                    if (hit && now - lastTap < 350 && this.selected === hit) this.flyTo(hit);
                    else this.select(hit);
                    lastTap = now;
                    this.spin.x = this.spin.y = 0;
                }
                start = null;
                this.wake();
            }
        };
        c.addEventListener('pointerup', end);
        c.addEventListener('pointercancel', end);
        c.addEventListener('contextmenu', (e) => e.preventDefault());
        c.addEventListener('wheel', (e) => {
            e.preventDefault();
            const unit = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 800 : 1;
            this.zoom(e.deltaY * unit * 0.0022);
        }, {passive: false});
        c.tabIndex = 0;
        c.addEventListener('keydown', (e) => {
            const k = 0.06;
            if (e.key === 'ArrowLeft') e.shiftKey ? this.pan(40, 0) : this.rotate(-k, 0);
            else if (e.key === 'ArrowRight') e.shiftKey ? this.pan(-40, 0) : this.rotate(k, 0);
            else if (e.key === 'ArrowUp') e.shiftKey ? this.pan(0, 40) : this.rotate(0, k);
            else if (e.key === 'ArrowDown') e.shiftKey ? this.pan(0, -40) : this.rotate(0, -k);
            else if (e.key === '+' || e.key === '=') this.zoom(-0.25);
            else if (e.key === '-' || e.key === '_') this.zoom(0.25);
            else if (e.key === 'f' || e.key === 'F' || e.key === 'а' || e.key === 'А') this.flyTo(this.selected);
            else if (e.key === 'Enter' && this.selected) this.flyTo(this.selected);
            else return;
            e.preventDefault();
        });
    }

    pinchState(pointers) {
        const p = Array.from(pointers.values());
        return {x: (p[0].x + p[1].x) / 2, y: (p[0].y + p[1].y) / 2, d: Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y)};
    }

    // ---------------------------------------------------------------- the theatre (scenarios apart from the model)

    /** Hands the screen to a scenario; everything of the model is kept as it was. */
    startTheatre(theatre) {
        if (this.theatre) this.stopTheatre();
        this.kept = {focus: this.focus, logD: this.logD, goalLog: this.goalLog, dir: this.dir.clone(),
                     up: this.up.clone(), fov: this.camera.fov, playing: this.playing, rate: this.rate,
                     selected: this.selected, highlights: this.highlights};
        this.flight = null;
        this.timeAnim = null;
        this.select(null);
        const c = theatre.sim.camera;
        this.theatre = theatre;
        this.logD = this.goalLog = c.log;
        this.dir.fromArray(c.dir || [0, 0.4, 1]).normalize();
        this.up.set(0, 1, 0);
        this.spin.x = this.spin.y = 0;
        this.camera.fov = theatre.sim.fov || 50;
        this.shiftY = 0;
        this.camera.clearViewOffset();
        this.camera.updateProjectionMatrix();
        this.emit('theatre', theatre);
        this.wake();
    }

    stopTheatre() {
        const th = this.theatre;
        if (!th) return;
        this.theatre = null;
        th.dispose();
        const k = this.kept;
        this.focus = k.focus;
        this.logD = k.logD;
        this.goalLog = k.goalLog;
        this.dir.copy(k.dir);
        this.up.copy(k.up);
        this.camera.fov = k.fov;
        this.camera.updateProjectionMatrix();
        this.spin.x = this.spin.y = 0;
        this.highlights = k.highlights;
        this.lastTime = 0;
        this.emit('theatre', null);
        this.wake();
    }

    theatreFrame(dt) {
        const th = this.theatre;
        let busy = th.frame(dt);
        if (Math.abs(this.goalLog - this.logD) > 1e-4) {
            this.logD += (this.goalLog - this.logD) * Math.min(1, dt * 6);
            busy = true;
        }
        if (Math.abs(this.spin.x) + Math.abs(this.spin.y) > 1e-4) {
            this.rotate(this.spin.x, this.spin.y);
            this.spin.x *= 0.88;
            this.spin.y *= 0.88;
            busy = true;
        }
        const d = Math.pow(10, this.logD);
        const cam = this.camera;
        cam.up.copy(this.up);
        cam.position.copy(th.target).addScaledVector(this.dir, d);
        cam.lookAt(th.target);
        cam.near = Math.max(d * 1e-4, th.sim.near || 1e-6);
        cam.far = Math.max(d * 1e5, th.sim.far || 0);
        cam.updateProjectionMatrix();
        cam.updateMatrixWorld();
        th.u.pixel.value = th.pixelScale(this.height, cam.fov, this.renderer.getPixelRatio());
        if (this.bloom) this.bloom.strength = th.sim.bloom !== undefined ? th.sim.bloom : 0.85;
        this.draw();
        this.updateLabels();
        this.emit('frame');
        this.frameNo++;
        if (busy || th.playing || !th.ready) this.wake();
    }

    // ---------------------------------------------------------------- frames

    wake() {
        if (this.awake || document.hidden) return;
        this.awake = true;
        requestAnimationFrame((time) => this.frame(time));
    }

    frame(time) {
        this.awake = false;
        if (this.slowTimer) {
            clearTimeout(this.slowTimer);
            this.slowTimer = 0;
        }
        const raw = this.lastTime ? (time - this.lastTime) / 1000 : 0;
        const dt = Math.min(0.1, raw);
        this.lastTime = time;
        if (this.theatre) {
            this.theatreFrame(dt);
            return;
        }
        let busy = false, clockOnly = false;

        if (this.timeAnim) {
            const a = this.timeAnim, k = Math.min(1, (time - a.start) / a.ms);
            const e = k * k * (3 - 2 * k);
            this.t = a.from + (a.to - a.from) * e;
            this.emit('time', this.t);
            busy = true;
            if (k >= 1) {
                this.timeAnim = null;
                a.done();
            }
        } else if (this.playing && this.rate) {
            this.t += this.rate * Math.min(1, raw) * 1000;
            this.emit('time', this.t);
            clockOnly = true;
        }

        if (this.flight) {
            busy = true;
            const f = this.flight, k = Math.min(1, (time - f.start) / f.ms);
            const e = k * k * (3 - 2 * k);
            const to = this.convert(f.object.pos(new THREE.Vector3()), f.object.level, f.common, new THREE.Vector3());
            this.focus = {level: f.common, pos: f.from.clone().lerp(to, e)};
            this.logD = core.flightLog(f.fromLog, f.toLog, f.sepLog, k);
            this.goalLog = this.logD;
            if (f.toDir) this.dir.copy(f.fromDir).lerp(f.toDir, e).normalize();
            if (k >= 1) {
                this.flight = null;
                this.focus = {object: f.object};
                this.logD = this.goalLog = f.toLog;
                f.done();
            }
        } else {
            if (Math.abs(this.goalLog - this.logD) > 1e-4) {
                this.logD += (this.goalLog - this.logD) * Math.min(1, dt * 9);
                busy = true;
            }
            if (Math.abs(this.spin.x) + Math.abs(this.spin.y) > 1e-4) {
                this.rotate(this.spin.x, this.spin.y);
                this.spin.x *= 0.88;
                this.spin.y *= 0.88;
                busy = true;
            }
            this.retarget();
        }
        const min = this.minLog();
        if (this.logD < min) this.logD = this.goalLog = min;

        // Levels: weights from the distance to what each one is about.
        const active = Math.max(core.activeLevel(this.logD), this.focusLevel());
        if (active !== this.active) {
            this.active = active;
            this.emit('level', active);
        }
        const f = this.focusLevel();
        for (let j = 1; j <= 6; j++) {
            let logD = this.logD;
            if (j < f) {
                const cam = this.cameraIn(j, tmp);
                logD = Math.log10(Math.max(1, cam.length() * UNIT[j]));
            }
            this.local[j] = logD;
            let w = core.weight(j, logD);
            // Inside a star cluster, a nebula, a galaxy or at a black hole the level of the object stays around it.
            if (j === f && logD < core.BANDS[j][1] && this.vicinity.holds(j)) w = 1;
            if (Math.abs(w - this.weights[j]) > 1e-3) busy = busy || this.weights[j] > 0 || w > 0;
            this.weights[j] = w;
            const L = this.levels[j];
            const near = core.weight(j, logD - 0.6) > 0 || core.weight(j, logD + 0.6) > 0;
            if ((w > 0 || near) && !L.loading) L.load();
            if (w === 0 && !near) {
                if (!L.idleSince) L.idleSince = time;
                else if (time - L.idleSince > 20000 && L.loaded && L.release) L.release();
            } else L.idleSince = 0;
        }
        const goalUp = tmp2.fromArray(core.upOf(Math.min(active, Math.max(f, active))));
        if (this.up.angleTo(goalUp) > 1e-3) {
            this.up.lerp(goalUp, Math.min(1, dt * 2.5)).normalize();
            busy = true;
        }

        const goal = this.theatre ? 0 : this.shiftGoal;
        if (Math.abs(goal - this.shiftY) > 0.5) {
            this.shiftY += (goal - this.shiftY) * Math.min(1, dt * 8);
            busy = true;
        } else this.shiftY = goal;
        if (this.shiftY > 0.5) this.camera.setViewOffset(this.width, this.height, 0, this.shiftY, this.width, this.height);
        else if (this.camera.view && this.camera.view.enabled) this.camera.clearViewOffset();
        this.camera.up.copy(this.up);
        this.camera.position.set(0, 0, 0);
        this.camera.lookAt(-this.dir.x, -this.dir.y, -this.dir.z);
        this.camera.updateMatrixWorld();
        if (this.vicinity.update(time / 1000)) busy = true;

        this.frames = [];
        for (let j = 6; j >= 1; j--) {
            const L = this.levels[j];
            if (!L.loaded) continue;
            const w = this.weights[j];
            L.fade.value = w;
            if (w <= 0.002) continue;
            const cam = this.cameraIn(j, new THREE.Vector3());
            const D = Math.pow(10, this.logD) / UNIT[j];
            L.root.position.copy(cam).negate();
            const frame = {t: this.t, date: this.date(), w: w, cam: cam, D: D, logD: this.local[j], active: active,
                           level: j, time: time / 1000, engine: this};
            if (L.update(frame) === true) busy = true;
            L.root.updateMatrixWorld(true);
            this.frames.push(frame);
        }
        // The bright core of a galaxy would swallow its arms in the glow.
        // Nor may a star that fills the screen burn it white.
        if (this.bloom) this.bloom.strength = (0.85 - 0.3 * core.smooth(19.6, 20.6, this.logD)) * (this.narrow ? 0 : 1) *
            (1 - 0.8 * this.vicinity.glare);
        this.draw();
        this.updateLabels();
        this.emit('frame');
        this.frameNo++;

        if (this.bench) {
            const b = this.bench;
            busy = true;
            // Frames while a level, a texture or a shader is still loading say nothing: the measure starts over.
            if (this.levels.some((L) => L && L.loading && !L.loaded)) {
                b.start = 0;
                b.times = [];
            } else if (!b.start) {
                b.start = time;
                b.warm = 0;
            } else if (++b.warm > 15) b.times.push(dt * 1000);
            if (b.start && time - b.start > 2500 && b.times.length >= 30) {
                // The median: one long frame (the garbage collector, a texture sent to the card) does not decide.
                const sorted = b.times.slice().sort((x, y) => x - y);
                const avg = sorted[Math.floor(sorted.length / 2)];
                this.bench = null;
                const tier = core.adjustTier(this.tier, avg);
                if (tier !== this.tier) {
                    this.setTier(tier);
                    this.emit('benchmark', tier);
                }
            }
        }
        if (busy || this.levels.some((L) => L && L.loading && !L.loaded)) this.wake();
        else if (clockOnly) {
            // A clock at a few seconds or a minute per second moves nothing visibly between frames: four frames
            // a second are enough and leave the processor to the pupil's other work.
            if (Math.abs(this.rate) <= 60) this.slowTimer = setTimeout(() => this.wake(), 250);
            else this.wake();
        }
    }

    /** Zooming out past the object's level turns the camera around the centre of the new level. */
    retarget() {
        if (!this.zoomedOut) return;
        this.zoomedOut = false;
        const f = this.focusLevel();
        if (this.active <= f) return;
        const centre = this.centreOf(this.active);
        if (!centre || (this.focus.object && this.focus.object === centre)) return;
        if (this.focus.object && this.focus.object.level >= this.active) return;
        this.flyTo(centre, {log: this.goalLog, seconds: 0.9});
    }

    draw() {
        if (this.composer) this.composer.render();
        else {
            this.renderer.setRenderTarget(null);
            this.drawLevels();
        }
    }

    drawLevels() {
        const r = this.renderer;
        if (this.theatre) {
            this.theatre.render(r, this.camera);
            return;
        }
        r.setClearColor(0x000000, 1);
        r.clear(true, true, false);
        const cam = this.camera;
        this.frames.forEach((frame) => {
            const L = this.levels[frame.level];
            cam.near = Math.max(1e-9, Math.min(frame.D * 1e-3, L.nearLimit ? L.nearLimit(frame) : Infinity));
            cam.far = Math.max(frame.D * 1e7, 1e3);
            cam.updateProjectionMatrix();
            r.clearDepth();
            r.render(L.scene, cam);
        });
        this.vicinity.draw(r, cam);
    }

    // ---------------------------------------------------------------- projection, picking, labels

    /** Screen position of a point given in level j units; null when behind the camera. */
    project(j, pos, out) {
        const frame = this.frames.find((f) => f.level === j);
        if (!frame) return null;
        tmp.copy(pos).sub(frame.cam);
        const dist = tmp.length();
        tmp.applyMatrix4(this.camera.matrixWorldInverse);
        if (tmp.z >= 0) return null;
        const fov = this.camera.fov * Math.PI / 180;
        const f = this.height / 2 / Math.tan(fov / 2);
        out = out || {};
        out.x = this.width / 2 + tmp.x / -tmp.z * f;
        out.y = this.height / 2 - tmp.y / -tmp.z * f - this.shiftY;
        out.dist = dist;
        out.pxPerUnit = f / -tmp.z;
        return out;
    }

    /** Screen position of a point given from the camera (any units, scene axes); null behind the camera. */
    projectView(v, out) {
        tmp.copy(v).applyMatrix4(this.camera.matrixWorldInverse);
        if (tmp.z >= 0) return null;
        const f = this.height / 2 / Math.tan(this.camera.fov * Math.PI / 360);
        out = out || {};
        out.x = this.width / 2 + tmp.x / -tmp.z * f;
        out.y = this.height / 2 - tmp.y / -tmp.z * f - this.shiftY;
        return out;
    }

    /** Pixels of the lower part of the screen covered by a panel (the card on a phone). */
    setInset(px) {
        this.shiftGoal = Math.max(0, Math.min(this.height * 0.3, px / 2));
        this.wake();
    }

    pick(x, y) {
        if (this.theatre) return null;
        let best = null, bestScore = Infinity;
        const p = {};
        for (const frame of this.frames) {
            if (frame.w < 0.35) continue;
            const L = this.levels[frame.level];
            const bias = frame.level === this.active ? 0 : 6;
            for (const o of L.objects) {
                if (o.hidden && o.hidden()) continue;
                const s = this.project(frame.level, o.pos(tmp2), p);
                if (!s) continue;
                const radiusPx = (o.radius / UNIT[frame.level]) * s.pxPerUnit;
                const d = Math.hypot(s.x - x, s.y - y);
                const reach = Math.max(14, radiusPx);
                if (d <= reach) {
                    const score = (radiusPx > 14 ? 0 : d) + bias - (o.priority || 0) * 0.01;
                    if (score < bestScore) { bestScore = score; best = o; }
                }
            }
            const points = L.pickPoints(frame);
            if (points.length) {
                const n = core.nearest(points, x, y, 12);
                if (n) {
                    const score = Math.hypot(n[0] - x, n[1] - y) + bias + 2;
                    if (score < bestScore) { bestScore = score; best = n[2]; }
                }
            }
        }
        return best;
    }

    updateLabels() {
        const items = [];
        if (this.theatre) {
            if (this.labelsOn) this.theatre.labels(this.camera, this.width, this.height).forEach((l) => {
                items.push({x: l.x, y: l.y, w: l.text.length * 7 + 6, h: 16, text: l.text, priority: 900, drawn: true});
            });
        } else if (this.labelsOn) {
            const p = {};
            for (const frame of this.frames) {
                if (frame.w < 0.5) continue;
                const L = this.levels[frame.level];
                const objects = L.labelObjects ? L.labelObjects(frame) : L.objects;
                for (const o of objects) {
                    if (!o.label) continue;
                    if (o.hidden && o.hidden()) continue;
                    // Levels behind the active one (the stars behind the Earth) name only their brightest.
                    if (frame.level > this.active && (o.priority || 0) < 50 && o !== this.selected &&
                        this.highlights.indexOf(o) < 0) continue;
                    const s = this.project(frame.level, o.pos(tmp2), p);
                    if (!s) continue;
                    // A name behind a star of the close view is hidden by it.
                    const v = this.vicinity;
                    if (v.blockers.length && v.blocks(tmp2.sub(frame.cam), s.dist * UNIT[frame.level])) continue;
                    const radiusPx = (o.radius / UNIT[frame.level]) * s.pxPerUnit;
                    if (o.labelFrom && s.dist * UNIT[frame.level] > o.labelFrom) continue;
                    if (radiusPx > this.height * 0.6) continue;
                    const text = this.opts.name(o);
                    items.push({x: s.x + Math.min(radiusPx, 60), y: s.y, w: text.length * 7 + 6, h: 16, text: text,
                                object: o, priority: (o.priority || 0) + (frame.level === this.active ? 50 : 0) +
                                (o === this.selected ? 500 : 0) + (this.highlights.indexOf(o) >= 0 ? 400 : 0)});
                }
                if (L.programLabels) L.programLabels.forEach((d) => {
                    const s = this.project(frame.level, d.pos, p);
                    if (s) items.push({x: s.x, y: s.y, w: d.text.length * 7 + 6, h: 16, text: d.text, priority: 950,
                                       drawn: true});
                });
                if (L.drawLabels) L.drawLabels.forEach((d) => {
                    const s = this.project(frame.level, d.pos, p);
                    if (s) items.push({x: s.x, y: s.y, w: d.text.length * 7 + 6, h: 16, text: d.text, priority: 900,
                                       drawn: true});
                });
            }
            // Names in the close view: planets of other stars, the stars round Sgr A*, a companion.
            this.vicinity.labels.forEach((d) => {
                const s = this.projectView(d.pos, p);
                if (s) items.push({x: s.x + Math.min(d.off, 60), y: s.y, w: d.text.length * 7 + 6, h: 16, text: d.text,
                                   priority: 880, drawn: true});
            });
        }
        const placed = core.placeLabels(items, this.width, this.height).slice(0, 36);
        while (this.labelPool.length < placed.length) {
            const el = document.createElement('button');
            el.type = 'button';
            el.className = 'cz-label';
            el.addEventListener('click', () => {
                if (el._object) {
                    if (this.selected === el._object) this.flyTo(el._object);
                    else this.select(el._object);
                }
            });
            this.labelsBox.appendChild(el);
            this.labelPool.push(el);
        }
        this.labelPool.forEach((el, i) => {
            const item = placed[i];
            if (!item) {
                if (!el.hidden) el.hidden = true;
                return;
            }
            el.hidden = false;
            if (el._text !== item.text) {
                el.textContent = item.text;
                el._text = item.text;
            }
            el._object = item.object || null;
            el.classList.toggle('cz-label-on', item.object === this.selected && !!item.object);
            el.classList.toggle('cz-label-drawn', !!item.drawn);
            el.classList.toggle('cz-label-mark', this.highlights.indexOf(item.object) >= 0);
            el.style.transform = 'translate(' + Math.round(item.box.l) + 'px,' + Math.round(item.box.t) + 'px)';
        });
    }

    /** Pixels per metre at the focus: for the scale ruler. */
    metresPerPixel() {
        const fov = this.camera.fov * Math.PI / 180;
        const unit = this.theatre ? this.theatre.sim.unit || 0 : 1;
        return 2 * Math.pow(10, this.logD) * unit * Math.tan(fov / 2) / this.height;
    }

    find(name) {
        if (!name || !this.index) return null;
        const key = core.normalize(name);
        return this.index.find((o) => (o.keys || (o.keys = o.names.map(core.normalize))).indexOf(key) >= 0) || null;
    }

    setHighlights(list) {
        this.highlights = list;
        this.wake();
    }
}

function sceneOf(v) { return new THREE.Vector3(v[0], v[2], -v[1]); }
