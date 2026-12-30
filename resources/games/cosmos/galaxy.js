/* Level 4: the Milky Way (units: thousands of light-years from the centre). A model on real parameters: the bar at
 * 27° to the line Sun–centre, four logarithmic arms, the bulge, dust lanes and star-forming regions; the Sun
 * 26 thousand light-years from the centre. The Galaxy turns with the clock (a flat rotation curve).
 */
import * as THREE from 'three';
import {Level, object, core, glow, random, gauss, fromGalactocentric, SUN_GALACTIC} from './level.js';
import {PARTICLES, DISC} from './shaders.js';
import {deepSize} from './near.js';

const tmpCam = new THREE.Vector3();
const ARM_K = Math.log(1.5) / (Math.PI / 2);   // four arms 1.5 times apart: pitch ≈ 14.5°

/**
 * Particles of a disc galaxy in its own plane (x, y), z up, in `scale` units per thousand light-years.
 * kind: 'milky' (bar and four arms), 'andromeda' (wide arms, big bulge), 'flocculent' (patchy).
 * Returns {stars: {position, size, tint}, dust: {...}}.
 */
export function makeGalaxy(kind, count, scale, seed) {
    const rand = random(seed || 7);
    const stars = {position: [], size: [], tint: []};
    const dust = {position: [], size: [], tint: []};
    const big = kind === 'andromeda' ? 1.35 : kind === 'flocculent' ? 0.35 : 1;
    const push = (set, x, y, z, size, c) => {
        set.position.push(x * big * scale, y * big * scale, z * big * scale);
        set.size.push(size * big * scale);
        set.tint.push(c[0], c[1], c[2]);
    };
    const arms = kind === 'flocculent' ? 6 : 4;
    const barAngle = Math.PI - 27 * Math.PI / 180;
    const ub = [Math.cos(barAngle), Math.sin(barAngle)];
    const nDisk = Math.floor(count * 0.33), nArms = Math.floor(count * 0.36), nBulge = Math.floor(count * 0.14);
    const nBar = kind === 'milky' ? Math.floor(count * 0.07) : 0, nHII = Math.floor(count * 0.035);
    const nDust = Math.floor(count * 0.12);
    for (let i = 0; i < nDisk; i++) {
        const r = Math.min(58, -8.5 * Math.log(1 - rand() * 0.995) + 1.5);
        const a = rand() * Math.PI * 2;
        const h = gauss(rand) * (0.35 + 0.02 * r);
        const warm = Math.max(0, 1 - r / 30);
        push(stars, r * Math.cos(a), r * Math.sin(a), h, 0.22 + rand() * 0.25,
             [0.5 + 0.35 * warm, 0.45 + 0.25 * warm, 0.42 + 0.05 * warm].map((v) => v * 0.33));
    }
    for (let i = 0; i < nArms; i++) {
        const arm = Math.floor(rand() * arms);
        const major = kind !== 'milky' || arm % 2 === 0;
        if (!major && rand() < 0.45) continue;
        // Distance along the arm, from the bar out: theta from the radius 10 to 55.
        const r0 = 10 + Math.pow(rand(), 0.8) * 45;
        const base = kind === 'flocculent' ? 6 : 14 * Math.pow(1.5, arm % 4);
        const theta = Math.PI + Math.log(r0 / base) / ARM_K + (kind === 'flocculent' ? arm * 1.05 : 0);
        const spread = 0.8 + r0 * 0.035;
        const r = r0 + gauss(rand) * spread;
        const a = theta + gauss(rand) * 0.04;
        const blue = 0.55 + rand() * 0.45;
        push(stars, r * Math.cos(a), r * Math.sin(a), gauss(rand) * 0.25, 0.22 + rand() * 0.4,
             [0.55 * blue, 0.68 * blue, 1.0 * blue].map((v) => v * (major ? 0.36 : 0.24)));
    }
    for (let i = 0; i < nBulge; i++) {
        const r = Math.abs(gauss(rand)) * 3.6, a = rand() * Math.PI * 2, b = Math.acos(2 * rand() - 1);
        push(stars, r * Math.sin(b) * Math.cos(a), r * Math.sin(b) * Math.sin(a), r * Math.cos(b) * 0.62,
             0.3 + rand() * 0.3, [1.0, 0.76, 0.48].map((v) => v * 0.22));
    }
    for (let i = 0; i < nBar; i++) {
        const along = gauss(rand) * 6.5, across = gauss(rand) * 2.0;
        push(stars, ub[0] * along - ub[1] * across, ub[1] * along + ub[0] * across, gauss(rand) * 0.9,
             0.3 + rand() * 0.3, [1.0, 0.8, 0.55].map((v) => v * 0.25));
    }
    for (let i = 0; i < nHII; i++) {
        const arm = Math.floor(rand() * arms);
        const r0 = 12 + rand() * 38;
        const base = kind === 'flocculent' ? 6 : 14 * Math.pow(1.5, arm % 4);
        const theta = Math.PI + Math.log(r0 / base) / ARM_K + (kind === 'flocculent' ? arm * 1.05 : 0);
        const r = r0 + gauss(rand) * 0.9, a = theta + gauss(rand) * 0.03;
        push(stars, r * Math.cos(a), r * Math.sin(a), gauss(rand) * 0.15, 0.35 + rand() * 0.6,
             rand() < 0.7 ? [1.0, 0.32, 0.52].map((v) => v * 0.55) : [0.65, 0.8, 1.0].map((v) => v * 0.6));
    }
    for (let i = 0; i < nDust; i++) {
        const arm = Math.floor(rand() * arms);
        const r0 = 6 + rand() * 46;
        const base = kind === 'flocculent' ? 6 : 14 * Math.pow(1.5, arm % 4);
        const theta = Math.PI + Math.log(r0 / base) / ARM_K + (kind === 'flocculent' ? arm * 1.05 : 0) - 0.06;
        const r = r0 * 0.97 + gauss(rand) * (0.5 + r0 * 0.02), a = theta + gauss(rand) * 0.02;
        push(dust, r * Math.cos(a), r * Math.sin(a), gauss(rand) * 0.12, 0.7 + rand() * 1.0, [0, 0, 0]);
    }
    return {stars: stars, dust: dust};
}

const DISC_KINDS = {
    milky: {arms: 4, bar: 1, armWeight: 1.0, flocculent: 0, big: 1, gain: 0.5,
            core: [1.0, 0.7, 0.42], disk: [0.78, 0.72, 0.66], arm: [0.55, 0.7, 1.0]},
    andromeda: {arms: 4, bar: 0, armWeight: 0.55, flocculent: 0, big: 1.35, gain: 0.5,
                core: [1.0, 0.76, 0.5], disk: [0.8, 0.74, 0.66], arm: [0.62, 0.74, 1.0]},
    flocculent: {arms: 6, bar: 0, armWeight: 0.8, flocculent: 1, big: 0.35, gain: 0.55,
                 core: [1.0, 0.82, 0.6], disk: [0.7, 0.74, 0.8], arm: [0.55, 0.72, 1.0]}
};

/**
 * The smooth light of a spiral galaxy, a square on the galaxy's own plane (x, y), `scale` scene units per
 * thousand light-years, like makeGalaxy(). uniforms.spin turns the pattern (millions of years).
 */
export function galaxyDisc(kind, fade, scale) {
    const k = DISC_KINDS[kind];
    const uniforms = {
        fade: fade, spin: {value: 0}, arms: {value: k.arms}, armK: {value: ARM_K}, bar: {value: k.bar},
        barAngle: {value: Math.PI - 27 * Math.PI / 180}, armWeight: {value: k.armWeight},
        flocculent: {value: k.flocculent}, gain: {value: k.gain},
        coreColor: {value: new THREE.Color(...k.core)}, diskColor: {value: new THREE.Color(...k.disk)},
        armColor: {value: new THREE.Color(...k.arm)}
    };
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(124, 124, 1, 1), new THREE.ShaderMaterial({
        vertexShader: DISC.vertex, fragmentShader: DISC.fragment, uniforms: uniforms,
        transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending
    }));
    mesh.scale.setScalar(k.big * scale);
    mesh.frustumCulled = false;
    mesh.renderOrder = -1;
    return {mesh: mesh, uniforms: uniforms};
}

export function particleMaterial(fade, opts) {
    opts = opts || {};
    const uniforms = {pixel: {value: 1}, fade: fade, spin: {value: 0}, maxSize: {value: opts.maxSize || 28},
                      dark: {value: opts.dark ? 1 : 0}};
    const mat = new THREE.ShaderMaterial({
        vertexShader: PARTICLES.vertex, fragmentShader: PARTICLES.fragment, uniforms: uniforms,
        transparent: true, depthWrite: false
    });
    if (opts.dark) {
        mat.blending = THREE.CustomBlending;
        mat.blendEquation = THREE.AddEquation;
        mat.blendSrc = THREE.ZeroFactor;
        mat.blendDst = THREE.OneMinusSrcAlphaFactor;
    } else mat.blending = THREE.AdditiveBlending;
    return mat;
}

export function particles(set, mat) {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(set.position, 3));
    g.setAttribute('size', new THREE.Float32BufferAttribute(set.size, 1));
    g.setAttribute('tint', new THREE.Float32BufferAttribute(set.tint, 3));
    const p = new THREE.Points(g, mat);
    p.frustumCulled = false;
    return p;
}

/** The rotation from a galaxy's own plane (galactic axes) to the scene axes. */
export function galacticMatrix() {
    const col = (v) => {
        const e = core.galToEq(v);
        return new THREE.Vector3(e[0], e[2], -e[1]);
    };
    return new THREE.Matrix4().makeBasis(col([1, 0, 0]), col([0, 1, 0]), col([0, 0, 1]));
}

// Known objects of the Galaxy, when the data files are not there: [en, ru, kind, l°, b°, ly].
const KNOWN = [
    ['Orion Nebula', 'Туманность Ориона', 'nebula', 209.0, -19.4, 1344],
    ['Pleiades', 'Плеяды', 'cluster', 166.6, -23.5, 444],
    ['Crab Nebula', 'Крабовидная туманность', 'nebula', 184.6, -5.8, 6500],
    ['Eagle Nebula', 'Туманность Орёл', 'nebula', 17.0, 0.8, 5700],
    ['Lagoon Nebula', 'Туманность Лагуна', 'nebula', 6.0, -1.2, 4100],
    ['Carina Nebula', 'Туманность Киля', 'nebula', 287.6, -0.6, 7500],
    ['Omega Centauri', 'Омега Центавра', 'globular', 309.1, 15.0, 17090],
    ['47 Tucanae', '47 Тукана', 'globular', 305.9, -44.9, 14700],
    ['M13', 'M13 (скопление в Геркулесе)', 'globular', 59.0, 40.9, 22200]
];

const KIND_COLOR = {nebula: '#ff7aa8', cluster: '#9cc7ff', globular: '#ffd59a', remnant: '#8fe6ff',
                    planetary: '#7affd2', blackhole: '#ffb070'};

export class GalaxyLevel extends Level {
    constructor(engine, number) {
        super(engine, number);
        this.group = new THREE.Group();
        this.group.matrixAutoUpdate = false;
        this.group.matrix.copy(galacticMatrix());
        this.root.add(this.group);
        const sun = fromGalactocentric(SUN_GALACTIC[0], SUN_GALACTIC[1], SUN_GALACTIC[2], 1000);
        this.objects.push(object(4, {id: 'sgr-a', en: 'Sagittarius A*', ru: 'Стрелец A*', ky: 'Жаа A*',
                                     kind: 'blackhole', radius: 4 * core.horizon(4.297e6), priority: 80, label: true,
                                     view: 20.55, wide: true, stops: [20.55, 17.3, 15.0, 11.3],
                                     alias: ['Центр Галактики', 'Galactic Center', 'Галактиканын борбору'],
                                     info: {d: 26000, mass: 4.3e6 * 1.989e30},
                                     pos: (out) => out.set(0, 0, 0)}));
        this.objects.push(object(4, {id: 'sun-galaxy', en: 'Sun', ru: 'Солнце', ky: 'Күн', kind: 'star', radius: 0,
                                     priority: 90, label: true, nosearch: true, redirect: () => engine.find('Sun'),
                                     hidden: () => engine.weights[3] > 0.4, info: {},
                                     pos: (out) => out.copy(sun)}));
        this.sunPos = sun;
    }

    async build() {
        const e = this.engine;
        this.disc = galaxyDisc('milky', this.discFade = {value: 1}, 1);
        this.group.add(this.disc.mesh);
        this.generate();
        this.centre = glow(this.fade, '#ffcf96', 0.35, 2.6);
        this.centre.scale.setScalar(9);
        this.sunMark = glow({value: 1}, '#fff1c8', 2.0, 3.0);
        this.root.add(this.centre, this.sunMark);
        const [clusters, nebulae] = await Promise.all([e.data('clusters.json'), e.data('nebulae.json')]);
        let list = [];
        if (Array.isArray(clusters)) list = list.concat(clusters.map((c) => Object.assign({kind: 'globular'}, c)));
        if (Array.isArray(nebulae)) list = list.concat(nebulae);
        if (!list.length) {
            list = KNOWN.map((k) => {
                const g = core.galactic(k[3], k[4], k[5]);
                return {en: k[0], ru: k[1], kind: k[2], x: g[0] + SUN_GALACTIC[0], y: g[1], z: g[2] + SUN_GALACTIC[2],
                        d: k[5]};
            });
        }
        this.marks = [];
        list.forEach((c) => {
            // Sgr A* is the centre of this level already.
            if (c.x === undefined || c.en === 'Sagittarius A*') return;
            const pos = fromGalactocentric(c.x, c.y, c.z, 1000);
            const kind = c.kind || c.type || 'nebula';
            const g = glow(this.fade, KIND_COLOR[kind] || '#ffffff', kind === 'globular' ? 0.45 : 1.0, 2.4);
            g.position.copy(pos);
            this.root.add(g);
            const size = deepSize(c.en);
            const hole = c.en === 'Cygnus X-1';
            const rec = object(4, {
                id: 'gal:' + c.en, en: c.en, ru: c.ru || c.en, ky: c.ky || c.ru || c.en, kind: kind,
                radius: hole ? 4 * core.horizon(21.2) : 0,
                priority: kind === 'globular' ? 15 : 30, label: kind !== 'globular' || /Omega|47 Tuc|M13/.test(c.en),
                info: hole ? {d: c.d, type: c.type, mass: 21.2 * 1.989e30} : {d: c.d, type: c.type},
                // The whole nebula or cluster in the picture, or Cygnus X-1 with its star.
                view: hole ? 10.8 : size ? Math.log10(size * core.LY * 1.8)
                    : Math.log10((c.d > 30000 ? 400 : 120) * core.LY),
                pos: (out) => out.copy(pos)
            });
            this.objects.push(rec);
            this.marks.push({glow: g, pos: pos, object: rec, size: (size || 10) / 1000, base: kind === 'globular' ? 0.45 : 1.0});
        });
        this.engine.rebuildIndex();
    }

    generate() {
        if (this.stars) {
            this.group.remove(this.stars, this.dust);
            this.stars.geometry.dispose();
            this.dust.geometry.dispose();
        }
        const tier = core.TIERS[this.engine.tier];
        const g = makeGalaxy('milky', tier.galaxy, 1, 2026);
        this.starMat = this.starMat || particleMaterial(this.fade, {maxSize: 34});
        this.dustMat = this.dustMat || particleMaterial(this.fade, {dark: true, maxSize: 40});
        this.stars = particles(g.stars, this.starMat);
        this.dust = particles(g.dust, this.dustMat);
        this.group.add(this.stars, this.dust);
        this.builtFor = this.engine.tier;
    }

    setTier() {
        if (this.loaded) this.generate();
    }

    release() {
        if (!this.stars) return;
        this.group.remove(this.stars, this.dust);
        this.stars.geometry.dispose();
        this.dust.geometry.dispose();
        this.stars = null;
        this.released = true;
    }

    update(frame) {
        const e = this.engine;
        if (this.released) {
            this.released = false;
            this.generate();
        }
        const myr = (frame.t - e.now) / (core.YEAR_MS * 1e6);
        // From inside the disc (near the Sun) the sheet would cover half the sky: it appears as the camera rises.
        this.toPlane = this.toPlane || this.group.matrix.clone().invert();
        const local = tmpCam.copy(frame.cam).applyMatrix4(this.toPlane);
        this.discFade.value = frame.w * core.smooth(0.8, 6, Math.abs(local.z) + Math.max(0, local.length() - 70));
        this.disc.uniforms.spin.value = myr;
        [this.starMat, this.dustMat].forEach((m) => {
            m.uniforms.pixel.value = e.renderer.getPixelRatio();
            m.uniforms.spin.value = myr;
        });
        this.sunMark.position.copy(this.sunPos);
        this.sunMark.scale.setScalar(frame.cam.distanceTo(this.sunPos) * 0.01);
        this.sunMark.material.uniforms.fade.value = frame.w * (1 - e.weights[3]) * core.smooth(19.2, 19.9, frame.logD);
        (this.marks || []).forEach((m) => {
            const d = frame.cam.distanceTo(m.pos);
            m.glow.scale.setScalar(Math.max(m.size * 0.6, d * 0.006));
            // Close to a nebula its soft mark gives way: from inside it would be a grey veil over the sky.
            m.glow.material.uniforms.intensity.value = m.base * core.smooth(m.size * 1.5, m.size * 8, d);
            // The close view draws the object itself.
            m.glow.visible = e.vicinity.fadeOf(m.object) < 0.98;
        });
        // The glow of the bulge is light from far stars: from inside the middle it would cover the whole sky.
        const inside = frame.cam.length();
        this.centre.material.uniforms.intensity.value = 0.35 * core.smooth(0.3, 4, inside);
        // Inside the bulge its particles stay specks of light, not blots across the screen.
        const near = core.smooth(0.5, 15, inside);
        this.starMat.uniforms.maxSize.value = 3 + 31 * near;
        this.dustMat.uniforms.maxSize.value = 4 + 36 * near;
        return false;
    }
}
