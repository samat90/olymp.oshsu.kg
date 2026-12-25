/* «Код Вселенной», scenario: a core-collapse supernova and what it leaves. Units: astronomical units and seconds.
 *
 * The star is a red supergiant like Betelgeuse: about 20 solar masses, a radius of 900 solar radii, 3500 K, its
 * surface a few huge convective cells. Its iron core (1.4 solar masses, the size of the Earth) collapses in about
 * 0.3 s into a neutron star 20 km across; the bounce launches a shock, the neutrinos (99% of the energy) leave the star
 * at the speed of light in 35 minutes, the shock crosses the envelope in about a day and breaks out in a flash of
 * ultraviolet light. The ejecta fly apart at 10 000 km/s; the photosphere cools from tens of thousands of kelvin to
 * about 5000 K and fades within a year, and the thin glowing gas of the remnant shows its emission lines:
 * hydrogen Hα (656 nm, red), [O III] (501 nm, teal), [S II] (672 nm, deep red). Free expansion is homologous (every
 * piece keeps its speed, so the shape grows as a whole); later the swept-up gas brakes it, here so that after
 * 1000 years the remnant is 11 light-years across, like the Crab Nebula of SN 1054. Rayleigh–Taylor fingers and
 * filaments are drawn as particles. The neutron star in the centre is a pulsar: 30 turns a second, two beams along its
 * magnetic axis, and a bluish synchrotron glow of the wind it blows into the nebula.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {glow} from '../level.js';
import {random, gauss, byTier, stageAt, smooth} from '../theatre.js';
import {starSky} from './merger.js';

const AU = 1.495978707e11;
const R_STAR = 900 * 6.957e8 / AU;        // 4.19 AU
const C = 299792458 / AU;                 // AU per second
const V0 = 1.0e7 / AU;                    // 10 000 km/s in AU per second
const DAY = 86400, YEAR = 3.15576e7;
const T_BREAK = 1.0 * DAY;                // the shock reaches the surface
const T_BRAKE = 52 * YEAR;                // the swept-up gas brakes the ejecta: 5.5 ly of radius after 1000 years
const R_NS = 1.0e4 / AU;                  // 10 km

// Playback seconds → model seconds: [p0, p1, kind, a, b] with kind 'lin' (a, b in seconds) or 'log' (log10 |t|).
const SEGMENTS = [
    [0, 6, 'lin', -120 * DAY, -6 * DAY],
    [6, 9, 'neg', Math.log10(6 * DAY), 0],
    [9, 12, 'lin', -1, 1.5],
    [12, 22, 'log', Math.log10(1.5), Math.log10(2 * DAY)],
    [22, 34, 'log', Math.log10(2 * DAY), Math.log10(YEAR)],
    [34, 46, 'log', Math.log10(YEAR), Math.log10(100 * YEAR)],
    [46, 56, 'log', Math.log10(100 * YEAR), Math.log10(1000 * YEAR)],
    [56, 72, 'lin', 1000 * YEAR, 1000 * YEAR + 0.16]
];
const STARTS = [0, 8.6, 21.2, 27, 38, 52, 58, 66.5];

export const stages = [
    {ru: 'Красный сверхгигант вроде Бетельгейзе: 20 масс Солнца, радиус в 900 раз больше солнечного, 3500 K. ' +
         'Поверхность кипит огромными ячейками.',
     ky: 'Бетелгейзе сыяктуу кызыл супергигант: массасы Күндөн 20 эсе, радиусу Күндөн 900 эсе чоң, 3500 K. ' +
         'Бети чоң уячалар менен кайнап турат.'},
    {ru: 'Железное ядро размером с Землю за 0,3 с сжимается в нейтронную звезду 20 км в поперечнике. 99% энергии ' +
         'уносят нейтрино.',
     ky: 'Жердей темир өзөк 0,3 секундада туурасы 20 км болгон нейтрондук жылдызга чейин кысылат. Энергиянын 99% ' +
         'нейтринолор алып кетет.'},
    {ru: 'Ударная волна за сутки дошла до поверхности. Вспышка: несколько недель звезда светит ярче целой галактики.',
     ky: 'Сокку толкуну бир суткада бетине жетти. Жарк этүү: бир нече апта жылдыз бүтүндөй галактикадан жарык ' +
         'жанат.'},
    {ru: 'Оболочка разлетается со скоростью 10 000 км/с и остывает. Светятся водород (красный), кислород (бирюзовый) ' +
         'и сера.',
     ky: 'Кабык 10 000 км/с ылдамдык менен чачырап, муздайт. Суутек (кызыл), кычкылтек (көгүш-жашыл) жана күкүрт ' +
         'жарык чыгарат.'},
    {ru: 'Элементы тяжелее железа рождаются в таких взрывах и при слиянии нейтронных звёзд. Железо в нашей крови ' +
         'тоже сделано в звёздах.',
     ky: 'Темирден оор элементтер ушундай жарылууларда жана нейтрондук жылдыздар кошулганда жаралат. Каныбыздагы ' +
         'темир да жылдыздарда жасалган.'},
    {ru: 'Через 1000 лет — туманность шириной 11 световых лет, как Крабовидная. Её вспышку в 1054 году записали ' +
         'астрономы Китая.',
     ky: '1000 жылдан кийин — туурасы 11 жарык жыл болгон тумандуулук, Краб сыяктуу. Анын 1054-жылкы жарк этишин ' +
         'Кытай астрономдору жазып калышкан.'},
    {ru: 'В центре — пульсар: нейтронная звезда делает 30 оборотов в секунду, и два её луча скользят по небу, как ' +
         'свет маяка.',
     ky: 'Борборунда — пульсар: нейтрондук жылдыз секундасына 30 жолу айланат, эки нуру асманды маяктын жарыгындай ' +
         'шыпырат.'},
    {ru: 'Бетельгейзе может взорваться в ближайшие 100 000 лет. До неё 640 световых лет — для Земли это безопасно.',
     ky: 'Бетелгейзе жакынкы 100 000 жылда жарылышы мүмкүн. Ага чейин 640 жарык жыл — Жер үчүн бул коопсуз.'}
];

export const note = {
    ru: 'Модель на реальных числах. Пульсар и его лучи показаны крупнее, вращение в конце замедлено в 100 раз.',
    ky: 'Чыныгы сандар менен түзүлгөн модель. Пульсар менен анын нурлары чоңураак көрсөтүлгөн, аягында айлануу ' +
        '100 эсе жайлатылган.'
};

/** Model seconds since the collapse at playback second p. */
function timeAt(p) {
    for (const [p0, p1, kind, a, b] of SEGMENTS) {
        if (p > p1 && p1 !== 72) continue;
        const k = Math.max(0, Math.min(1, (p - p0) / (p1 - p0)));
        if (kind === 'lin') return a + (b - a) * k;
        if (kind === 'neg') return -Math.pow(10, a + (b - a) * k);
        return Math.pow(10, a + (b - a) * k);
    }
    return SEGMENTS[SEGMENTS.length - 1][4];
}

/** Model seconds per playback second. */
function rateAt(p) {
    for (const [p0, p1, kind, a, b] of SEGMENTS) {
        if (p >= p1 && p1 !== 72) continue;
        if (kind === 'lin') return (b - a) / (p1 - p0);
        return Math.abs(timeAt(p)) * Math.LN10 * Math.abs(b - a) / (p1 - p0);
    }
    return 0.01;
}

/** Radius of the ejecta (AU) at t: free expansion, then braking by the gas around. */
function ejecta(t) {
    const dt = Math.max(0, t - T_BREAK);
    return R_STAR + V0 * dt * Math.pow(1 + dt / T_BRAKE, -0.6);
}

/** Blackbody colour (linear RGB, about unit brightness) for a temperature in kelvin. */
export const BLACKBODY = /* glsl */`
vec3 cz_bb(float T) {
    float t = max(T, 1000.0) / 100.0;
    float r = t <= 66.0 ? 1.0 : clamp(1.292936 * pow(max(t - 60.0, 1e-3), -0.1332047), 0.0, 1.0);
    float g = t <= 66.0 ? clamp(0.3900816 * log(t) - 0.6318414, 0.0, 1.0)
                        : clamp(1.1298909 * pow(max(t - 60.0, 1e-3), -0.0755148), 0.0, 1.0);
    float b = t >= 66.0 ? 1.0 : (t <= 19.0 ? 0.0 : clamp(0.5432068 * log(max(t - 10.0, 1e-3)) - 1.1962541, 0.0, 1.0));
    return pow(max(vec3(r, g, b), vec3(1e-6)), vec3(2.2));
}
`;

const STAR = {
    vertex: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vLocal = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPos = mv.xyz;
    vNormal = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
uniform float temp;
uniform float power;
uniform float cells;
uniform float mottle;
uniform float xray;
uniform float dissolve;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${BLACKBODY}
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 V = normalize(-vPos + vec3(0.0, 0.0, 1e-9));
    float mu = clamp(dot(N, V), 0.0, 1.0);
    vec3 p = vLocal;
    // A red supergiant: a few giant convective cells (bright hot plumes, darker cool gas), small granules on top.
    float big = cz_fbm(p * 1.35 + vec3(0.0, cells * 0.3, cells * 0.17));
    float hotCells = smoothstep(-0.2, 0.26, big);
#ifdef LOW
    float gran = 0.0;
#else
    float gran = cz_noise(p * 9.0 + vec3(cells * 0.5)) + 0.5 * cz_noise(p * 21.0 - vec3(cells * 0.8));
#endif
    float rsg = 0.22 + 1.05 * hotCells + 0.2 * gran;
    // The young fireball: plumes of the Rayleigh–Taylor instability.
    float fire = 0.45 + 0.95 * hotCells + 0.2 * gran;
    float b = max(mix(rsg, fire, mottle), 0.05);
    float limb = mix(0.18 + 0.82 * pow(max(mu, 1e-4), 0.75), 0.5 + 0.5 * mu, mottle);
    // Cooler, redder light from the limb, where we see higher layers.
    vec3 c = cz_bb(temp * (0.8 + 0.2 * b) * mix(0.8 + 0.2 * mu, 0.92 + 0.08 * mu, mottle)) * b * limb * power;
    c *= mix(vec3(1.0, 0.82, 0.66), vec3(1.0), mottle);
    // The thinning photosphere breaks up into clumps rather than fading evenly.
    float keep = smoothstep(dissolve - 0.12, dissolve + 0.12, 0.5 + cz_fbm(p * 2.6 + 5.0));
    float a = mix(1.0, 0.25 + 0.6 * cz_sq(1.0 - mu), xray) * keep;
    gl_FragColor = vec4(c * keep, a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A sphere seen as a glowing shell: bright at its rim (the shock front inside the star). */
const SHELL = {
    vertex: STAR.vertex,
    fragment: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
uniform vec3 color;
uniform float intensity;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 V = normalize(-vPos + vec3(0.0, 0.0, 1e-9));
    float mu = abs(dot(N, V));
    float rim = pow(max(1.0 - mu, 1e-4), 2.5);
    float n = 0.75 + 0.5 * cz_noise(vLocal * 6.0);
    gl_FragColor = vec4(color * (rim * 1.4 + 0.08) * n * intensity, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Particles of the remnant: comoving positions grown by R, sizes too; four kinds with their own brightness. */
const EJECTA = {
    vertex: /* glsl */`
attribute float size;
attribute vec3 tint;
attribute float kind;
uniform float R;
uniform float pixel;
uniform float maxSize;
uniform vec4 gains;
uniform float hot;
uniform vec3 hotColor;
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 mv = modelViewMatrix * vec4(position * R, 1.0);
    float d = max(-mv.z, 1e-12);
    float px = size * R * pixel / d;
    float shown = clamp(px, 1.0, maxSize);
    float g = kind < 0.5 ? gains.x : (kind < 1.5 ? gains.y : (kind < 2.5 ? gains.z : gains.w));
    vAlpha = g * clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    vColor = mix(tint, hotColor, kind > 2.5 ? 0.0 : hot);
    gl_PointSize = shown;
    gl_Position = projectionMatrix * mv;
    if (g <= 0.0) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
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
    float g = exp(-r2 * 3.2) + 0.12 * exp(-r2 * 1.2);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The neutron star: hot, bluish white, hotter at the magnetic poles (local ±y). */
const NSTAR = {
    vertex: STAR.vertex,
    fragment: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
uniform float intensity;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 V = normalize(-vPos + vec3(0.0, 0.0, 1e-9));
    float mu = clamp(dot(N, V), 0.0, 1.0);
    vec3 p = normalize(vLocal + vec3(1e-9));
    float pole = exp(-(1.0 - abs(p.y)) * 9.0);
    float crust = 0.92 + 0.08 * cz_noise(p * 5.0);
    vec3 c = mix(vec3(0.55, 0.7, 1.0), vec3(1.0), pole) * (0.35 + 0.65 * mu) * crust * (1.0 + 3.0 * pole);
    gl_FragColor = vec4(c * intensity, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A beam of light along local +y and −y: bright on its axis, fading along its length. */
const BEAM = {
    vertex: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying float vAlong;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vAlong = abs(position.y);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPos = mv.xyz;
    vNormal = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying float vAlong;
uniform vec3 color;
uniform float intensity;
uniform float start;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    if (vAlong < start) discard;
    vec3 N = normalize(vNormal);
    vec3 V = normalize(-vPos + vec3(0.0, 0.0, 1e-9));
    float face = cz_sq(abs(dot(N, V)));
    float along = exp(-vAlong * 2.6) * smoothstep(start, start + 0.04, vAlong);
    gl_FragColor = vec4(color * face * along * intensity, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

const H_ALPHA = [1.0, 0.16, 0.1], N_II = [1.0, 0.36, 0.14], O_III = [0.16, 0.85, 0.72], S_II = [0.85, 0.06, 0.12];
const SYNC = [0.55, 0.66, 1.0];

/** A cheap 3D value noise for clumping the gas (JS, used once). */
function valueNoise(seed) {
    const rand = random(seed), table = new Float32Array(4096);
    for (let i = 0; i < table.length; i++) table[i] = rand();
    const h = (x, y, z) => table[((x * 73856093) ^ (y * 19349663) ^ (z * 83492791)) & 4095];
    return (x, y, z) => {
        const ix = Math.floor(x), iy = Math.floor(y), iz = Math.floor(z);
        const fx = x - ix, fy = y - iy, fz = z - iz;
        const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy), sz = fz * fz * (3 - 2 * fz);
        const l = (a, b, k) => a + (b - a) * k;
        return l(l(l(h(ix, iy, iz), h(ix + 1, iy, iz), sx), l(h(ix, iy + 1, iz), h(ix + 1, iy + 1, iz), sx), sy),
                 l(l(h(ix, iy, iz + 1), h(ix + 1, iy, iz + 1), sx), l(h(ix, iy + 1, iz + 1), h(ix + 1, iy + 1, iz + 1),
                                                                       sx), sy), sz);
    };
}

export default class Supernova {
    constructor(theatre) {
        this.th = theatre;
        this.duration = 72;
        this.camera = {log: 1.12, min: -6.8, max: 7, dir: [0.35, 0.3, 1]};
        this.bloom = 0.85;
        this.unit = AU;
        this.near = 1e-13;
        this.far = 1e9;
        this.target = new THREE.Vector3();
        this.tmp = new THREE.Vector3();
    }

    async build() {
        const th = this.th, low = th.tier === 'low';
        this.sky = starSky(th, 0.8);
        th.scene.add(this.sky);

        // The star, later the photosphere of the fireball.
        const seg = byTier(th, [64, 96, 128]);
        this.starU = {
            temp: {value: 3500}, power: {value: 0.9}, cells: {value: 0}, mottle: {value: 0}, xray: {value: 0},
            dissolve: {value: 0}
        };
        const sm = new THREE.ShaderMaterial({
            vertexShader: STAR.vertex, fragmentShader: STAR.fragment, uniforms: this.starU, transparent: true,
            defines: low ? {LOW: 1} : {}
        });
        this.star = new THREE.Mesh(new THREE.SphereGeometry(1, seg, seg / 2), sm);
        this.star.renderOrder = 0;
        th.scene.add(this.star);
        this.halo = glow({value: 1}, '#ff6a2a', 0.5, 2.2);
        this.halo.renderOrder = 1;
        th.scene.add(this.halo);

        // Inside the star while it is see-through: the core, the shock, the neutrinos.
        this.core = glow({value: 1}, '#ffd9a8', 1, 3.0);
        this.core.material.depthTest = false;
        this.core.renderOrder = 5;
        th.scene.add(this.core);
        this.shockU = {color: {value: new THREE.Color(1.0, 0.85, 0.55)}, intensity: {value: 0}};
        this.shock = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 24), new THREE.ShaderMaterial({
            vertexShader: SHELL.vertex, fragmentShader: SHELL.fragment, uniforms: this.shockU,
            transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending,
            side: THREE.DoubleSide
        }));
        this.shock.renderOrder = 5;
        th.scene.add(this.shock);
        {
            const n = byTier(th, [1500, 2500, 4000]), rand = random(3);
            const pos = new Float32Array(n * 3), tint = new Float32Array(n * 3), size = new Float32Array(n);
            const kind = new Float32Array(n);
            for (let i = 0; i < n; i++) {
                const u = 2 * rand() - 1, a = rand() * Math.PI * 2, s = Math.sqrt(1 - u * u), r = 1 - 0.04 * rand();
                pos.set([r * s * Math.cos(a), r * u, r * s * Math.sin(a)], i * 3);
                const w = 0.5 + 0.5 * rand();
                tint.set([0.6 * w, 0.8 * w, 1.0 * w], i * 3);
                size[i] = 0.006 + 0.006 * rand();
            }
            this.nu = this.cloud(pos, tint, size, kind, 6);
            this.nu.material.depthTest = false;
            this.nu.renderOrder = 6;
        }

        // The flash of the shock breakout and the glare of the young supernova.
        this.flash = glow({value: 1}, '#c8dcff', 0, 2.4);
        this.flash.renderOrder = 7;
        th.scene.add(this.flash);

        this.buildRemnant();
        this.buildPulsar();
    }

    /** Points with the EJECTA material. */
    cloud(pos, tint, size, kind, maxSize) {
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        g.setAttribute('tint', new THREE.BufferAttribute(tint, 3));
        g.setAttribute('size', new THREE.BufferAttribute(size, 1));
        g.setAttribute('kind', new THREE.BufferAttribute(kind, 1));
        const m = new THREE.ShaderMaterial({
            vertexShader: EJECTA.vertex, fragmentShader: EJECTA.fragment,
            uniforms: {
                R: {value: 1}, pixel: this.th.u.pixel, maxSize: {value: maxSize}, gains: {value: new THREE.Vector4()},
                hot: {value: 0}, hotColor: {value: new THREE.Color(1.0, 0.72, 0.45)}
            },
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        });
        const p = new THREE.Points(g, m);
        p.frustumCulled = false;
        this.th.scene.add(p);
        return p;
    }

    /** The expanding remnant: filaments, Rayleigh–Taylor fingers, diffuse gas, the synchrotron nebula. */
    buildRemnant() {
        const th = this.th, rand = random(1054), noise = valueNoise(7);
        const n = byTier(th, [7000, 16000, 30000]);
        const pos = new Float32Array(n * 3), tint = new Float32Array(n * 3), size = new Float32Array(n);
        const kind = new Float32Array(n);
        // The remnant is an ellipsoid (the Crab is about 11 × 7 light-years), tilted.
        const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.4, 0.7, 0.25));
        const axes = new THREE.Vector3(1, 0.68, 0.74), v = new THREE.Vector3();
        let k = 0;
        const put = (x, y, z, col, s, kd) => {
            if (k >= n) return;
            v.set(x * axes.x, y * axes.y, z * axes.z).applyQuaternion(q);
            pos.set([v.x, v.y, v.z], k * 3);
            tint.set(col, k * 3);
            size[k] = s;
            kind[k] = kd;
            k++;
        };
        const species = () => {
            const r = rand();
            return r < 0.42 ? N_II : r < 0.66 ? H_ALPHA : r < 0.8 ? S_II : O_III;
        };
        const vary = (c, w) => [c[0] * w, c[1] * w, c[2] * w];
        const randDir = (out) => {
            const u = 2 * rand() - 1, a = rand() * Math.PI * 2, s = Math.sqrt(1 - u * u);
            return out.set(s * Math.cos(a), u, s * Math.sin(a));
        };
        const d = new THREE.Vector3(), tdir = new THREE.Vector3(), tmp = new THREE.Vector3();
        // Filaments: curved threads on the shell.
        const nFil = Math.round(n * 0.52);
        while (k < nFil) {
            randDir(d);
            randDir(tdir).addScaledVector(d, -tdir.dot(d)).normalize();
            const r0 = 0.62 + 0.38 * Math.sqrt(rand()), len = 0.25 + 0.7 * rand();
            const base = species(), steps = Math.round(80 + 170 * len), w = 0.6 + 0.6 * rand();
            const ds = len / steps;
            let r = r0;
            for (let i = 0; i < steps && k < nFil; i++) {
                d.addScaledVector(tdir, ds).normalize();
                tdir.addScaledVector(d, -tdir.dot(d));
                tmp.crossVectors(d, tdir).normalize();
                tdir.addScaledVector(tmp, gauss(rand) * 0.9 * ds * 4).normalize();
                r = Math.max(0.5, Math.min(1.0, r + gauss(rand) * 0.006));
                const col = rand() < 0.15 ? species() : base, j = 0.007;
                put(d.x * r + gauss(rand) * j, d.y * r + gauss(rand) * j, d.z * r + gauss(rand) * j,
                    vary(col, w * (0.6 + 0.6 * rand())), 0.009 + 0.01 * rand(), 0);
            }
        }
        // Rayleigh–Taylor fingers: radial columns with mushroom heads.
        const nFin = nFil + Math.round(n * 0.2);
        while (k < nFin) {
            randDir(d);
            const tip = 0.72 + 0.28 * rand(), steps = 30 + Math.round(40 * rand());
            const base = rand() < 0.35 ? O_III : species();
            for (let i = 0; i < steps && k < nFin; i++) {
                const f = i / steps, r = 0.35 + (tip - 0.35) * f, spread = 0.008 + 0.045 * f * f * f;
                const col = f < 0.4 && rand() < 0.5 ? O_III : base;
                put(d.x * r + gauss(rand) * spread, d.y * r + gauss(rand) * spread, d.z * r + gauss(rand) * spread,
                    vary(col, 0.5 + 0.5 * rand()), 0.006 + 0.01 * rand(), 1);
            }
        }
        // Diffuse gas of the shell, clumped by noise.
        const nDif = nFin + Math.round(n * 0.12);
        while (k < nDif) {
            randDir(d);
            const r = 0.5 + 0.5 * Math.sqrt(rand());
            if (noise(d.x * 4 + 10, d.y * 4 + 10, d.z * 4 + 10) < 0.45 + 0.3 * rand()) continue;
            put(d.x * r, d.y * r, d.z * r, vary(rand() < 0.75 ? N_II : O_III, 0.4 + 0.3 * rand()),
                0.015 + 0.02 * rand(), 2);
        }
        // The synchrotron nebula of the pulsar wind, inside the filaments.
        while (k < n) {
            randDir(d);
            const r = 0.72 * Math.pow(rand(), 0.6);
            const w = 0.35 + 0.4 * rand();
            put(d.x * r, d.y * r * 0.85, d.z * r, vary(SYNC, w), 0.05 + 0.07 * rand(), 3);
        }
        this.maxSize = byTier(th, [28, 36, 44]);
        this.remnant = this.cloud(pos, tint, size, kind, this.maxSize);
        this.remnant.renderOrder = 3;
        this.syncGlow = glow({value: 1}, '#7d9cff', 0, 1.6);
        this.syncGlow.renderOrder = 2;
        th.scene.add(this.syncGlow);
    }

    buildPulsar() {
        const th = this.th;
        // Spin axis tilted towards the camera; the magnetic axis 45° from it turns around it.
        this.spin = new THREE.Group();
        const axis = new THREE.Vector3(0.35, 1, -0.25).normalize();
        this.spin.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), axis);
        this.mag = new THREE.Group();
        this.tilt = new THREE.Group();
        this.tilt.rotation.z = Math.PI / 4;
        this.mag.add(this.tilt);
        this.spin.add(this.mag);
        th.scene.add(this.spin);

        this.nsU = {intensity: {value: 1}};
        this.ns = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 32), new THREE.ShaderMaterial({
            vertexShader: NSTAR.vertex, fragmentShader: NSTAR.fragment, uniforms: this.nsU
        }));
        this.ns.scale.setScalar(R_NS);
        this.ns.renderOrder = 4;
        this.tilt.add(this.ns);

        // Two beams: open cones from the poles.
        const cone = new THREE.CylinderGeometry(1, 0, 1, 40, 1, true);
        cone.translate(0, 0.5, 0);
        const back = cone.clone().rotateX(Math.PI);
        const both = new THREE.BufferGeometry();
        const merge = (list) => {
            const p = [], nn = [], idx = [];
            let off = 0;
            list.forEach((gg) => {
                p.push(...gg.attributes.position.array);
                nn.push(...gg.attributes.normal.array);
                gg.index.array.forEach((i) => idx.push(i + off));
                off += gg.attributes.position.count;
            });
            both.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
            both.setAttribute('normal', new THREE.Float32BufferAttribute(nn, 3));
            both.setIndex(idx);
        };
        merge([cone, back]);
        cone.dispose();
        back.dispose();
        this.beamU = {color: {value: new THREE.Color(0.7, 0.82, 1.0)}, intensity: {value: 0}, start: {value: 0}};
        this.beams = new THREE.Mesh(both, new THREE.ShaderMaterial({
            vertexShader: BEAM.vertex, fragmentShader: BEAM.fragment, uniforms: this.beamU,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
        }));
        this.beams.frustumCulled = false;
        this.beams.renderOrder = 6;
        this.tilt.add(this.beams);

        // Field lines of the dipole: r = L·sin²θ in the magnetic frame.
        const pts = [];
        [2.2, 3.5, 5.5].forEach((L) => {
            for (let m = 0; m < 6; m++) {
                const az = m / 6 * Math.PI * 2;
                let prev = null;
                for (let i = 0; i <= 64; i++) {
                    const th0 = Math.asin(Math.min(1, Math.sqrt(1 / L)));
                    const a = th0 + (Math.PI - 2 * th0) * i / 64, r = L * Math.sin(a) * Math.sin(a);
                    const p = [r * Math.sin(a) * Math.cos(az), r * Math.cos(a), r * Math.sin(a) * Math.sin(az)];
                    if (prev) pts.push(...prev, ...p);
                    prev = p;
                }
            }
        });
        const lg = new THREE.BufferGeometry();
        lg.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
        this.lines = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({
            color: 0x6f9cff, transparent: true, opacity: 0.0, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.lines.scale.setScalar(R_NS);
        this.lines.renderOrder = 4;
        this.tilt.add(this.lines);

        this.nsGlow = glow({value: 1}, '#bcd2ff', 0, 3.0);
        this.nsGlow.renderOrder = 7;
        th.scene.add(this.nsGlow);
    }

    update(p) {
        const t = timeAt(p);
        this.t = t;
        const cam = this.th.engine.camera, dCam = Math.max(cam.position.length(), 1e-12);
        // ---- the star until the breakout, then the photosphere of the fireball
        const broke = t >= T_BREAK;
        const xray = smooth(8.4, 9.4, p) * (1 - smooth(T_BREAK * 0.8, T_BREAK, t));
        this.starU.xray.value = xray;
        this.starU.cells.value = (Math.min(t, 0) + 120 * DAY) / (40 * DAY);
        const R = ejecta(t);
        this.R = R;
        if (!broke) {
            this.star.scale.setScalar(R_STAR);
            this.starU.temp.value = 3500;
            this.starU.mottle.value = 0;
            this.starU.power.value = 0.9;
            this.starU.dissolve.value = 0;
        } else {
            const dd = (t - T_BREAK) / DAY;
            const recede = 1 - 0.45 * smooth(80, 300, dd);
            this.star.scale.setScalar(R * 0.97 * recede);
            this.starU.temp.value = 4200 + 800 * (1 - smooth(60, 250, dd)) + 26000 * Math.exp(-dd / 1.3) +
                2500 * Math.exp(-dd / 20);
            this.starU.mottle.value = 1;
            this.starU.power.value = 0.5 + 2.0 * Math.exp(-dd / 0.6) + 0.45 * Math.exp(-dd / 30);
            this.starU.dissolve.value = 1.25 * smooth(120, 560, dd);
        }
        const fade = 1 - smooth(0.6, 1.25, this.starU.dissolve.value);
        this.star.visible = fade > 0.002;
        this.star.material.depthWrite = this.starU.dissolve.value < 0.3;
        this.halo.visible = this.star.visible;
        this.halo.position.set(0, 0, 0);
        this.halo.scale.setScalar(this.star.scale.x * 2.3);
        this.halo.material.uniforms.intensity.value = (broke ? 0.3 : 0.42) * fade * (1 - 0.6 * xray);
        if (broke) this.halo.material.uniforms.color.value.setRGB(1.0, 0.75, 0.55);
        else this.halo.material.uniforms.color.value.setRGB(1.0, 0.42, 0.16);

        // ---- inside: the iron core collapses (0.3 s), bounces and flashes; the shock climbs out in a day
        const coreSize = R_STAR * (0.14 - 0.1 * smooth(-0.3, 0.3, t));
        const bounce = Math.exp(-Math.max(0, t - 0.3) / 2) * smooth(0.25, 0.35, t);
        this.core.visible = xray > 0.01;
        this.core.scale.setScalar(coreSize * (1 + 2.5 * bounce));
        this.core.material.uniforms.intensity.value = xray * (0.9 + 3.5 * bounce);
        this.core.material.uniforms.color.value.setRGB(1.0, 0.85 - 0.1 * (1 - bounce), 0.6 + 0.4 * bounce);
        const rShock = R_STAR * Math.pow(Math.max(0, t - 0.3) / T_BREAK, 0.8);
        this.shock.visible = xray > 0.01 && t > 0.3 && rShock > 0.01;
        this.shock.scale.setScalar(Math.max(rShock, 1e-6));
        this.shockU.intensity.value = xray * 0.9;
        const rNu = C * Math.max(0, t - 0.3);
        const nuFade = smooth(0.3, 3, t) * (1 - smooth(R_STAR * 2, R_STAR * 4.5, rNu));
        this.nu.visible = nuFade > 0.01 && rNu > 0.02;
        this.nu.material.uniforms.R.value = Math.max(rNu, 1e-6);
        this.nu.material.uniforms.gains.value.set(nuFade * 0.9, 0, 0, 0);

        // ---- the breakout flash (UV, hours) and the glare of the supernova (weeks)
        const dd = (t - T_BREAK) / DAY;
        const glare = broke ? 5 * Math.exp(-dd / 0.2) + 0.45 * Math.exp(-dd / 25) * (1 - smooth(60, 200, dd)) : 0;
        this.flash.visible = glare > 0.01;
        this.flash.scale.setScalar(R * 3.2);
        this.flash.material.uniforms.intensity.value = glare;

        // ---- the remnant: thin gas shows its lines once the photosphere is gone; the pulsar wind fills the inside
        const years = t / YEAR;
        const show = smooth(0.25, 2.0, years);
        const hot = 1 - smooth(1, 25, years);
        const dim = 1.3 - 0.35 * smooth(20, 600, years);
        const wind = smooth(30, 700, years);
        const u = this.remnant.material.uniforms;
        u.R.value = R;
        u.hot.value = hot * 0.4;
        u.gains.value.set(show * dim * 0.5, show * dim * 0.6, show * dim * 0.14, wind * 0.03);
        // From inside the nebula its threads must stay threads, not balls.
        u.maxSize.value = this.maxSize * (1 - 0.75 * (1 - smooth(R * 0.5, R * 1.5, dCam)));
        this.remnant.visible = show > 0.001;
        this.syncGlow.visible = wind > 0.01;
        this.syncGlow.scale.setScalar(R * 0.62);
        this.syncGlow.material.uniforms.intensity.value = 0.12 * wind * smooth(-1, 2, Math.log10(dCam / (R * 0.05)));

        // ---- the pulsar: born at the collapse, seen once the gas clears; 30 turns a second
        const spinPhase = p >= 56 ? 2 * Math.PI * 30 * (t - 1000 * YEAR) : 2 * Math.PI * 0.3 * p;
        this.mag.rotation.y = spinPhase;
        const visible = smooth(0.5, 3, years);
        const close = 1 - smooth(-4.5, -3.5, Math.log10(dCam));
        this.nsU.intensity.value = 0.4;
        this.ns.visible = dCam < 1e-4;
        this.lines.material.opacity = 0.35 * close;
        this.lines.visible = close > 0.01;
        this.nsGlow.visible = visible > 0.01;
        this.nsGlow.scale.setScalar(Math.max(dCam * 0.035, R_NS * 5));
        this.nsGlow.material.uniforms.intensity.value = visible * (0.9 - 0.65 * close);
        const beamLen = Math.min(dCam * 1.3, R * 0.55);
        this.beams.scale.set(beamLen * 0.14, beamLen, beamLen * 0.14);
        this.beamU.intensity.value = visible * smooth(40, 52, p) * (0.12 + 0.45 * close);
        this.beamU.start.value = R_NS * 1.02 / beamLen;
        this.beams.visible = this.beamU.intensity.value > 0.01;
        this.sky.place();
        return this.target;
    }

    autoLog(p) {
        const t = timeAt(p), e = this.th.engine;
        // A phone held upright sees less across: step back.
        const tall = e.width < e.height ? 0.3 : 0;
        if (p < 21) return 1.12 - 0.08 * smooth(8, 11, p) + tall;
        const fit = Math.log10(Math.max(ejecta(t) * (2.5 + 0.8 * (1 - smooth(30, 36, p))), 14));
        if (p < 58) return Math.max(1.04, fit) + tall;
        const neb = Math.log10(ejecta(timeAt(58)) * 2.5) + tall;
        return neb + (-6.3 + tall * 0.6 - neb) * smooth(59.5, 66, p);
    }

    /** A span of time; whole years in Kyrgyz are written here (жыл). */
    span(seconds) {
        const y = seconds / YEAR;
        if (this.th.lang === 'ky' && seconds >= 730 * DAY && y < 1e4) return this.th.num(Math.round(y)) + '\u00a0жыл';
        return this.th.span(seconds);
    }

    clock(p) {
        const t = timeAt(p);
        return (t < 0 ? '−' : '+') + this.span(Math.abs(t));
    }

    rate(speed, p) {
        const r = rateAt(p) * speed;
        if (r < 1) {
            const slow = 1 / r, n = slow >= 10 ? Math.round(slow) : Math.round(slow * 10) / 10, text = this.th.num(n);
            if (this.th.lang === 'ky') return text + ' эсе жай';
            return 'в ' + text + ' ' + window.Cosmos.core.plural(n, ['раз', 'раза', 'раз']) + ' медленнее';
        }
        return this.th.perSecond(this.span(r));
    }

    stage(p) { return stageAt(STARTS, p); }

    labels(p) {
        const ky = this.th.lang === 'ky', out = [];
        const d = this.th.engine.camera.position.length();
        if (p > 56 && d < R_NS * 400) {
            // Under the star, starting a little to the left, so the words stay on a narrow screen.
            const cam = this.th.engine.camera, e = cam.matrixWorld.elements;
            this.tmp.set(-e[0] * 0.9 - e[4] * 1.6, -e[1] * 0.9 - e[5] * 1.6, -e[2] * 0.9 - e[6] * 1.6)
                .multiplyScalar(R_NS);
            out.push({pos: this.tmp, text: ky ? 'Нейтрондук жылдыз' : 'Нейтронная звезда'});
        }
        else if (p > 47 && p < 60) out.push({pos: this.tmp.set(0, 0, 0), text: ky ? 'Пульсар' : 'Пульсар'});
        return out;
    }
}
