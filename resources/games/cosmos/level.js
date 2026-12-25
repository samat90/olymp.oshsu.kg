/* «Код Вселенной»: what every level of scale has — its scene, its fade, its objects, the layer for drawings. */
import * as THREE from 'three';
import {LINES, GLOW} from './shaders.js';

export const core = window.Cosmos.core;

/** A random generator with a seed: every pupil sees the same Galaxy. */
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

/** Astronomical vector (array) → THREE.Vector3 in scene axes. */
export function scene(v, out) {
    return (out || new THREE.Vector3()).set(v[0], v[2], -v[1]);
}

export function radec(raDeg, decDeg, dist) {
    const a = raDeg * Math.PI / 180, d = decDeg * Math.PI / 180;
    return [dist * Math.cos(d) * Math.cos(a), dist * Math.cos(d) * Math.sin(a), dist * Math.sin(d)];
}

/** Galactocentric light-years (spec frame) → scene vector in the units `unitLy` light-years. */
export function fromGalactocentric(x, y, z, unitLy, out) {
    return scene(core.galToEq([x / unitLy, y / unitLy, z / unitLy]), out);
}

export const SUN_GALACTIC = [-26000, 0, 65];

export function lineMaterial(fade, color, opacity) {
    return new THREE.ShaderMaterial({
        vertexShader: LINES.vertex, fragmentShader: LINES.fragment,
        uniforms: {fade: fade, color: {value: new THREE.Color(color)}, opacity: {value: opacity}},
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
    });
}

export function line(points, fade, color, opacity, loop) {
    const geometry = new THREE.BufferGeometry().setFromPoints(points);
    const mat = lineMaterial(fade, color, opacity);
    return loop ? new THREE.LineLoop(geometry, mat) : new THREE.Line(geometry, mat);
}

const QUAD = new THREE.PlaneGeometry(2, 2);

/** A glowing billboard: size in scene units (set .scale), colour in linear HDR. */
export function glow(fade, color, intensity, power, rays) {
    const mat = new THREE.ShaderMaterial({
        vertexShader: GLOW.vertex, fragmentShader: GLOW.fragment,
        uniforms: {
            fade: fade, color: {value: new THREE.Color(color)}, intensity: {value: intensity},
            power: {value: power || 2.0}, rays: {value: rays ? 1 : 0}, time: {value: 0}
        },
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
    });
    const mesh = new THREE.Mesh(QUAD, mat);
    mesh.frustumCulled = false;
    return mesh;
}

/**
 * An object pupils can find, open and fly to. pos(out) gives its position in the level's scene units.
 * radius: metres (0 for points). info: fields of its card.
 */
export function object(level, fields) {
    const o = Object.assign({
        level: level, kind: 'star', radius: 0, priority: 0, labelFrom: 0, info: {}, pos: (out) => out.set(0, 0, 0)
    }, fields);
    o.id = o.id || (level + ':' + o.en);
    o.names = [o.en, o.ru, o.ky].concat(o.alias || []).filter(Boolean);
    return o;
}

export class Level {
    constructor(engine, number) {
        this.engine = engine;
        this.number = number;
        this.unit = core.UNIT[number];
        this.scene = new THREE.Scene();
        this.root = new THREE.Group();
        this.scene.add(this.root);
        this.drawings = new THREE.Group();
        this.root.add(this.drawings);
        this.fade = {value: 0};
        this.objects = [];
        this.loaded = false;
        this.loading = null;
        this.idleSince = 0;
    }

    load() {
        if (!this.loading) {
            this.loading = this.build().catch((e) => { console.error(e); }).then(() => {
                this.loaded = true;
                this.engine.levelLoaded(this);
            });
        }
        return this.loading;
    }

    async build() { /* each level fills its scene */ }

    /** Called before the pass: frame = {t, date, w, cam (camera position, scene units), D (camera distance,
     * scene units), logD, active, engine}. */
    update(frame) { /* moves and lights */ }

    /** Screen points to pick when the level is in front: [[x, y, object], ...]. */
    pickPoints() { return []; }

    /** Frees what lives on the graphics card (the level is far away). */
    release() { /* levels with heavy buffers */ }

    clearDrawings() {
        this.drawings.children.slice().forEach((child) => {
            this.drawings.remove(child);
            if (child.geometry && child.geometry !== QUAD) child.geometry.dispose();
            if (child.material) child.material.dispose();
        });
    }
}

export function disposeTree(node) {
    node.traverse((child) => {
        if (child.geometry && child.geometry !== QUAD) child.geometry.dispose();
        if (child.material) {
            Object.values(child.material.uniforms || {}).forEach((u) => {
                if (u && u.value && u.value.isTexture) u.value.dispose();
            });
            child.material.dispose();
        }
    });
}

const ZAXIS = new THREE.Vector3(0, 0, 1);

/**
 * Turns a sphere so that its texture sits as on the real body: the pole and the prime meridian from
 * Astronomy.RotationAxis (axis.north: equatorial vector, axis.spin: degrees). Longitude 0 is the middle of the map.
 */
export function orient(mesh, axis) {
    const P = new THREE.Vector3(axis.north.x, axis.north.y, axis.north.z).normalize();
    const Q = new THREE.Vector3().crossVectors(ZAXIS, P);
    if (Q.lengthSq() < 1e-12) Q.set(1, 0, 0);
    Q.normalize();
    const R = new THREE.Vector3().crossVectors(P, Q);
    const W = axis.spin * Math.PI / 180;
    const x = Q.clone().multiplyScalar(Math.cos(W)).addScaledVector(R, Math.sin(W));
    const z = Q.clone().multiplyScalar(Math.sin(W)).addScaledVector(R, -Math.cos(W));
    const m = new THREE.Matrix4().makeBasis(scene([x.x, x.y, x.z]), scene([P.x, P.y, P.z]), scene([z.x, z.y, z.z]));
    mesh.quaternion.setFromRotationMatrix(m);
}

/** A position from Astronomy (equatorial vector in au) → scene vector in `units` per au. */
export function astro(v, perAu, out) {
    return (out || new THREE.Vector3()).set(v.x * perAu, v.z * perAu, -v.y * perAu);
}

/** The view-space position of a point given in a level's scene units (camera at the level's camera). */
export function toView(engine, frame, pos, out) {
    return out.copy(pos).sub(frame.cam).applyMatrix4(engine.camera.matrixWorldInverse);
}
