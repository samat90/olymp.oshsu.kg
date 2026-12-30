/* «Код Вселенной»: the theatre — scenarios that run apart from the model of the Universe (a collision of galaxies,
 * a black hole, a supernova …). The engine hands its renderer, camera and input over to a theatre while one plays and
 * gets them back with everything as it was.
 *
 * A scenario is a module in sims/ whose default export is a class:
 *
 *     constructor(theatre)  sets duration (seconds of playback at ×1), camera {log, min, max, dir: [x, y, z]},
 *                           optionally bloom, unit (metres in one scene unit, for the ruler), fov
 *     async build()         fills theatre.scene
 *     update(p, dt)         puts everything where it is at playback second p (p only grows between seeks; a seek
 *                           may jump either way); returns a camera target (Vector3) or nothing
 *     clock(p)              the text of the clock (model time at p)
 *     stage(p)              index into the module's export `stages` ([{ru, ky}]) shown under the title
 *     labels(p)             optional [{pos: Vector3, text}]
 *     autoLog(p)            optional camera distance (log10 of scene units) the theatre follows until the pupil zooms
 *     dispose()             optional, for what the scene tree does not hold
 *
 * Everything is computed in the browser; nothing goes to the server.
 */
import * as THREE from 'three';
import {MATH, CLIP} from './shaders.js';

export const SPEEDS = [0.25, 0.5, 1, 2, 4, 8];
const tmp = new THREE.Vector3();

/** Points whose size is given in scene units, with a soft round core; colour per point, additive light. */
export const POINTS = {
    vertex: /* glsl */`
attribute float size;
attribute vec3 tint;
uniform float pixel;
uniform float maxSize;
uniform float gain;
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    float d = max(-mv.z, 1e-6);
    float px = size * pixel / d;
    float shown = clamp(px, 1.0, maxSize);
    // A point smaller than a pixel keeps its light in one pixel; a point over the limit spreads it.
    vAlpha = gain * clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    vColor = tint;
    gl_PointSize = shown;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float g = exp(-r2 * 4.5) + 0.12 * exp(-r2 * 1.2);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

export class Theatre {
    /** engine: the Engine; Sim: the scenario class; meta: its entry of scenarios.js; strings: page strings. */
    constructor(engine, Sim, meta, stages, strings, lang) {
        this.engine = engine;
        this.meta = meta;
        this.stages = stages || [];
        this.s = strings;
        this.lang = lang;
        this.scene = new THREE.Scene();
        this.tier = engine.tier;
        this.p = 0;
        this.speed = 1;
        this.playing = false;
        this.ready = false;
        this.userZoom = false;
        this.target = new THREE.Vector3();
        // Uniforms shared by every material of the scenario.
        this.u = {pixel: {value: 1}, time: {value: 0}};
        this.listeners = [];
        this.sim = new Sim(this);
        this.duration = this.sim.duration || 60;
    }

    async start() {
        await this.sim.build();
        this.ready = true;
        this.playing = true;
        this.seek(0);
    }

    on(fn) { this.listeners.push(fn); }

    emit(what) { this.listeners.forEach((fn) => fn(what)); }

    /** Seconds of playback per real second → the model's own words for it. */
    rateText() {
        return this.sim.rate ? this.sim.rate(this.speed, this.p) : '×' + String(this.speed).replace('.', ',');
    }

    clockText() { return this.sim.clock ? this.sim.clock(this.p) : ''; }

    stageText() {
        const i = this.sim.stage ? this.sim.stage(this.p) : 0;
        const st = this.stages[Math.max(0, Math.min(this.stages.length - 1, i))];
        return st ? st[this.lang] || st.ru : '';
    }

    play(on) {
        if (on && this.p >= this.duration) this.seek(0);
        this.playing = on;
        this.engine.wake();
        this.emit('state');
    }

    setSpeed(dir) {
        const i = SPEEDS.indexOf(this.speed);
        this.speed = SPEEDS[Math.max(0, Math.min(SPEEDS.length - 1, (i < 0 ? 2 : i) + dir))];
        this.emit('state');
    }

    seek(p) {
        this.p = Math.max(0, Math.min(this.duration, p));
        this.jumped = true;
        this.engine.wake();
        this.emit('time');
    }

    /** One frame: the clock of the scenario, the scene, the camera target. */
    frame(dt) {
        if (!this.ready) return true;
        if (this.playing) {
            this.p = Math.min(this.duration, this.p + dt * this.speed);
            if (this.p >= this.duration) {
                this.playing = false;
                this.emit('state');
            }
        }
        this.u.time.value = this.p;
        const target = this.sim.update(this.p, this.playing ? dt * this.speed : 0, this.jumped);
        this.jumped = false;
        if (target) this.target.copy(target);
        if (!this.userZoom && this.sim.autoLog) {
            const goal = this.sim.autoLog(this.p);
            if (goal !== undefined) this.engine.goalLog = this.clampLog(goal);
        }
        this.emit('time');
        return this.playing || !!this.sim.animated;
    }

    clampLog(log) {
        const c = this.sim.camera;
        return Math.max(c.min, Math.min(c.max, log));
    }

    /** Screen pixels per scene unit at a distance of one unit (for point sizes). */
    pixelScale(height, fov, ratio) {
        return height * ratio / (2 * Math.tan(fov * Math.PI / 360));
    }

    render(renderer, camera) {
        renderer.setClearColor(0x000000, 1);
        renderer.clear(true, true, false);
        renderer.render(this.scene, camera);
    }

    labels(camera, width, height) {
        if (!this.sim.labels) return [];
        const out = [];
        const view = camera.getWorldDirection(new THREE.Vector3());
        this.sim.labels(this.p).forEach((l) => {
            tmp.copy(l.pos).sub(camera.position);
            if (tmp.dot(view) <= 0) return;
            tmp.copy(l.pos).project(camera);
            if (Math.abs(tmp.x) > 1.2 || Math.abs(tmp.y) > 1.2) return;
            out.push({x: (tmp.x + 1) / 2 * width + 6, y: (1 - tmp.y) / 2 * height, text: l.text});
        });
        return out;
    }

    dispose() {
        if (this.sim.dispose) this.sim.dispose();
        this.scene.traverse((child) => {
            if (child.geometry) child.geometry.dispose();
            if (child.material) {
                const list = Array.isArray(child.material) ? child.material : [child.material];
                list.forEach((m) => {
                    Object.values(m.uniforms || {}).forEach((u) => {
                        // Textures of tex/ belong to the engine's cache and outlive the scenario.
                        if (u && u.value && u.value.isTexture && !u.value.userData.shared) u.value.dispose();
                    });
                    m.dispose();
                });
            }
        });
        this.listeners = [];
    }

    // ---------------------------------------------------------------- helpers for scenarios

    /** A cloud of points: positions (Float32Array, 3 per point), tints (3 per point), sizes (1 per point). */
    points(positions, tints, sizes, opts) {
        opts = opts || {};
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(positions, 3));
        g.setAttribute('tint', new THREE.BufferAttribute(tints, 3));
        g.setAttribute('size', new THREE.BufferAttribute(sizes, 1));
        const m = new THREE.ShaderMaterial({
            vertexShader: POINTS.vertex, fragmentShader: POINTS.fragment,
            uniforms: {pixel: this.u.pixel, maxSize: {value: opts.maxSize || 24}, gain: {value: opts.gain || 1}},
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        });
        const p = new THREE.Points(g, m);
        p.frustumCulled = false;
        return p;
    }

    /** A texture of tex/ through the engine's cache (kept when the scenario ends). */
    texture(name, fallback, linear) {
        const t = this.engine.texture(name, fallback, linear);
        t.userData.shared = true;
        return t;
    }

    /** Words of the page for numbers and spans of time. */
    num(v, digits) { return window.Cosmos.core.num(v, digits); }

    years(y) {
        const s = this.s, a = Math.abs(y);
        if (a >= 1e9) return this.num(a / 1e9, a < 1e10 ? 1 : 0) + '\u00a0' + s.when.gyr;
        if (a >= 1e6) return this.num(a / 1e6, a < 1e7 ? 1 : 0) + '\u00a0' + s.when.myr;
        if (a >= 1e4) return this.num(a / 1e3, 0) + '\u00a0' + s.when.kyr;
        const n = Math.round(a);
        return this.num(n) + '\u00a0' + window.Cosmos.core.plural(n, s.scen.years);
    }

    /** A span of time in seconds in the unit that fits: "0,3 с", "12 мин", "5 ч", "40 сут", "3 года" … */
    span(seconds) {
        const s = this.s, a = Math.abs(seconds);
        if (a < 60) return this.num(a, a < 10 ? 1 : 0) + '\u00a0' + s.scen.sec;
        if (a < 3600) return this.num(a / 60, a < 600 ? 1 : 0) + '\u00a0' + s.units.min;
        if (a < 2 * 86400) return this.num(a / 3600, a < 36000 ? 1 : 0) + '\u00a0' + s.units.h;
        if (a < 730 * 86400) return this.num(a / 86400, 0) + '\u00a0' + s.units.d;
        return this.years(a / (365.25 * 86400));
    }

    later(text) { return this.s.when.later.replace('%s', text); }

    ago(text) { return this.s.when.ago.replace('%s', text); }

    /** "1 млрд лет/с" style speed from model seconds or years per playback second. */
    perSecond(text) { return text + '/' + this.s.scen.sec; }
}

/** Eases between keyframes [[p, value], ...] (smooth steps, values may be numbers). */
export function keyed(frames, p) {
    if (p <= frames[0][0]) return frames[0][1];
    for (let i = 1; i < frames.length; i++) {
        const a = frames[i - 1], b = frames[i];
        if (p <= b[0]) {
            const k = (p - a[0]) / (b[0] - a[0]);
            const e = k * k * (3 - 2 * k);
            return a[1] + (b[1] - a[1]) * e;
        }
    }
    return frames[frames.length - 1][1];
}

/** The last index whose start [p0, p1, …] is not after p. */
export function stageAt(starts, p) {
    let i = 0;
    while (i + 1 < starts.length && starts[i + 1] <= p) i++;
    return i;
}

export function smooth(e0, e1, x) {
    const t = Math.max(0, Math.min(1, (x - e0) / (e1 - e0)));
    return t * t * (3 - 2 * t);
}

/** A seeded random generator (the same scene for every pupil). */
export function random(seed) {
    let a = seed >>> 0;
    return function () {
        a = (a + 0x6D2B79F5) >>> 0;
        let t = a;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

export function gauss(rand) {
    let u = 0, v = 0;
    while (u === 0) u = rand();
    while (v === 0) v = rand();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

/** Particles per quality tier: [low, medium, high]. */
export function byTier(theatre, list) {
    return list[{low: 0, medium: 1, high: 2}[theatre.tier] || 0];
}
