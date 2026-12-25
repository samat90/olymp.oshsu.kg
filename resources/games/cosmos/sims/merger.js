/* «Код Вселенной», scenario: the merger of two black holes, a model of GW150914. Units: 100 km and seconds.
 *
 * LIGO measured black holes of 36 and 29 solar masses that merged into one of 62: three solar masses went into
 * gravitational waves within about 0.2 s, 1.3 billion light-years from us (detected on 14 September 2015).
 * The inspiral follows the post-Newtonian chirp of a circular orbit (Peters 1964): the separation shrinks as
 * a = M·(256/5·η·τ/M)^(1/4), τ being the time left, and the orbital phase is Φ = ∫ω dt with ω = sqrt(GM/a³),
 * which integrates to Φ = −(8/5)·(256/5·η)^(−3/8)·(τ/M)^(5/8). The orbit ends at a = 3.5 M, where the waves reach
 * 150 Hz as in the measured signal; then the plunge and one horizon that rings down in the 220 quasi-normal mode of a
 * Kerr hole with spin 0.67 (Berti et al. 2006: 272 Hz, decay time 3.7 ms).
 * The sheet of spacetime is dented by both masses (−GM/r) and carries the quadrupole wave
 * h ∝ A(t − r/c)·cos(2Φ(t − r/c) − 2φ), A ∝ 1/a, travelling outwards at the speed of light; the height of the waves
 * is exaggerated enormously, their pattern and timing are not.
 * Black holes are black spheres the size of their shadows (2.6 Schwarzschild radii) and bend the light of the stars
 * behind them (deflection 2rₛ/b and more near the photon ring).
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {byTier, smooth} from '../theatre.js';

const UNIT = 1e5;                         // metres in one scene unit
const MSUN_S = 4.925491e-6;               // G·M☉/c³, seconds
const M1 = 36, M2 = 29, MF = 62, MT = M1 + M2;
const MS = MT * MSUN_S;                   // total mass as time
const LM = MT * 1476.625 / UNIT;          // total mass as length (G·M/c²), scene units
const C = 299792.458e3 / UNIT;            // speed of light, units per second
const ETA = M1 * M2 / (MT * MT);
const KQ = 256 / 5 * ETA;
const K38 = Math.pow(KQ, -3 / 8);
const A_END = 3.5;                        // separation at the end of the inspiral, in M
const XM = Math.pow(A_END, 4) / KQ;       // τ/M left at that moment
const TAU_M = XM * MS;
const PHI_M = -1.6 * K38 * Math.pow(XM, 0.625);
const OM = Math.pow(A_END, -1.5) / MS;    // orbital angular velocity at the end, rad/s
const OQ = 1712;                          // ringdown, rad/s (272 Hz)
const TD = 3.7e-3;                        // ringdown decay time, s
const TB = 1.0e-3;                        // how fast the frequency goes over to the ringdown one
const TP = 3.5e-4;                        // the plunge
const RS = [2 * M1 * 1476.625 / UNIT, 2 * M2 * 1476.625 / UNIT, 2 * MF * 1476.625 / UNIT];  // Schwarzschild radii
const SHADOW = 2.598;                     // shadow radius / rₛ = √27 / 2
const T0 = -1.2, T_END = 0.16;            // seconds relative to the merger
const GRID_R = 450;
const WELL = 11, SOFT = 1.6, WAVE = 3.4;  // the look of the sheet

export const stages = [
    {ru: 'Две чёрные дыры в 36 и 29 масс Солнца кружат друг вокруг друга. Каждая размером с город: поперечник ' +
         'горизонта около 200 км.',
     ky: 'Массасы Күндөн 36 жана 29 эсе чоң эки кара тешик бири-биринин айланасында айланат. Ар бири шаардай: ' +
         'горизонтунун диаметри 200 км чамасында.'},
    {ru: 'Они теряют энергию на гравитационные волны — рябь самого пространства — и сближаются по спирали всё быстрее.',
     ky: 'Алар энергиясын гравитациялык толкундарга — мейкиндиктин өзүнүн толкунуна — жоготуп, спираль менен барган ' +
         'сайын тез жакындашат.'},
    {ru: 'Последние обороты: 75 оборотов в секунду, скорость — половина скорости света. Волны всё чаще и сильнее.',
     ky: 'Акыркы айлануулар: секундасына 75 айлануу, ылдамдыгы — жарык ылдамдыгынын жарымы. Толкундар жыштап, күчөйт.'},
    {ru: 'Слияние: одна чёрная дыра в 62 массы Солнца. Она дрожит, как колокол, и за сотые доли секунды успокаивается.',
     ky: 'Кошулуу: Күндөн 62 эсе оор бир кара тешик. Ал коңгуроодой титиреп, секунданын жүздөн бир үлүшүндө тынчыйт.'},
    {ru: 'Три массы Солнца ушли в энергию волн за 0,2 с. В тот миг это мощнее света всех звёзд видимой Вселенной.',
     ky: 'Күндүн үч массасы 0,2 секундада толкундардын энергиясына айланды. Ошол учурда бул көрүнгөн Ааламдагы ' +
         'бардык жылдыздардын жарыгынан күчтүү.'},
    {ru: 'Волны шли до Земли 1,3 млрд лет. 14 сентября 2015 года детекторы LIGO в 3000 км друг от друга уловили ' +
         'растяжение в тысячную долю протона.',
     ky: 'Толкундар Жерге 1,3 млрд жыл жетти. 2015-жылы 14-сентябрда бири-биринен 3000 км алыс LIGO детекторлору ' +
         'протондун миңден бир үлүшүндөй созулууну катташты.'},
    {ru: 'Так впервые напрямую поймали гравитационные волны и увидели слияние чёрных дыр. За это дали Нобелевскую ' +
         'премию 2017 года.',
     ky: 'Гравитациялык толкундар ушинтип биринчи жолу түз катталып, кара тешиктердин кошулушу көрүндү. Бул үчүн ' +
         '2017-жылы Нобель сыйлыгы берилди.'}
];

export const note = {
    ru: 'Модель события GW150914 по параметрам LIGO. Высота волн на сетке сильно преувеличена, время замедлено.',
    ky: 'LIGO маалыматтары боюнча GW150914 окуясынын модели. Тордогу толкундардын бийиктиги абдан чоңойтулган, ' +
        'убакыт жайлатылган.'
};

// Stages by model time (seconds relative to the merger).
const STAGE_T = [-Infinity, -0.55, -0.06, -0.0004, 0.006, 0.03, 0.105];

const f = (v) => v.toExponential(8);

/** GLSL: the strain of the wave that left the source at retarded time T (amplitude and phase 2Φ). */
const WAVE_GLSL = /* glsl */`
const float TAU_M = ${f(TAU_M)};
const float MS = ${f(MS)};
const float LM = ${f(LM)};
const float KQ = ${f(KQ)};
const float K38 = ${f(K38)};
const float PHI_M = ${f(PHI_M)};
const float OM = ${f(OM)};
const float OQ = ${f(OQ)};
const float TD = ${f(TD)};
const float TB = ${f(TB)};
const float A_END = ${f(A_END)};
vec2 cz_wave(float T) {
    if (T < 0.0) {
        float x = (TAU_M - T) / MS;
        float a = pow(max(KQ * x, 1e-6), 0.25);
        return vec2(A_END / a, 2.0 * (-1.6 * K38 * pow(max(x, 1e-6), 0.625)));
    }
    float psi = 2.0 * PHI_M + OQ * T + (2.0 * OM - OQ) * TB * (1.0 - exp(-T / TB));
    return vec2(exp(-T / TD) * (1.0 + 0.35 * (1.0 - exp(-T / 0.0006))), psi);
}
`;

/** The same in JS: [amplitude, phase]. */
function wave(T, out) {
    if (T < 0) {
        const x = (TAU_M - T) / MS;
        out[0] = A_END / Math.pow(KQ * x, 0.25);
        out[1] = 2 * (-1.6 * K38 * Math.pow(x, 0.625));
    } else {
        out[0] = Math.exp(-T / TD) * (1 + 0.35 * (1 - Math.exp(-T / 0.0006)));
        out[1] = 2 * PHI_M + OQ * T + (2 * OM - OQ) * TB * (1 - Math.exp(-T / TB));
    }
    return out;
}

/** Separation (units) and orbital phase at t; after the end of the inspiral, the plunge. */
function orbit(t, out) {
    if (t < 0) {
        const x = (TAU_M - t) / MS;
        out[0] = LM * Math.pow(KQ * x, 0.25);
        out[1] = -1.6 * K38 * Math.pow(x, 0.625);
    } else {
        out[0] = A_END * LM * Math.exp(-t / TP);
        out[1] = PHI_M + OM * t * (1 + 0.5 * t / TP);
    }
    return out;
}

/** Model seconds per playback second at model time t: the orbits turn at a pace the eye can follow. */
function rateAt(t) {
    if (t < 0) {
        const tau = TAU_M - t;
        const s = Math.max(0, Math.min(1, Math.log((TAU_M - T0) / tau) / Math.log((TAU_M - T0) / TAU_M)));
        const fOrb = Math.pow(KQ * tau / MS, -3 / 8) / MS / (2 * Math.PI);
        return (0.3 + 0.32 * s) / fOrb;
    }
    const rm = rateAt(-1e-9);
    return rm + (0.0021 - rm) * smooth(0, 0.0006, t) + 0.0099 * smooth(0.006, 0.04, t);
}

const DP = 0.005;

/** Playback second → model time, tabulated once by integrating the rate. */
function timeline() {
    const list = [];
    let t = T0;
    while (t < T_END) {
        list.push(t);
        const r = rateAt(t);
        t += rateAt(t + r * DP / 2) * DP;
    }
    list.push(T_END);
    return Float64Array.from(list);
}

/** GLSL: a sky of faint stars drawn per pixel, so that a lens can bend it (the same function everywhere). */
export const SKY_GLSL = /* glsl */`
vec3 cz_starLayer(vec3 d, float n, float density, float px) {
    vec3 i = floor(d * n);
    vec3 h = fract(sin(vec3(dot(i, vec3(127.1, 311.7, 74.7)), dot(i, vec3(269.5, 183.3, 246.1)),
                            dot(i, vec3(113.5, 271.9, 124.6)))) * 43758.5453);
    if (h.x > density) return vec3(0.0);
    vec3 s = normalize(i + 0.2 + 0.6 * h.yzx);
    vec3 e = d - s;
    float w = max(px * 1.25, 1e-5);
    float b = h.z * cz_sq(cz_sq(h.z));
    vec3 tint = mix(vec3(1.0, 0.72, 0.5), vec3(0.7, 0.82, 1.0), fract(h.y * 7.3));
    return tint * b * exp(-dot(e, e) / (w * w));
}
vec3 cz_sky(vec3 d, float px, float haze) {
    vec3 c = cz_starLayer(d, 70.0, 0.3, px) * 2.2 + cz_starLayer(d, 190.0, 0.22, px) * 0.7;
    if (haze > 0.0) {
        float n = cz_noise(d * 2.2) + 0.5 * cz_noise(d * 5.1 + 3.0);
        c += haze * vec3(0.05, 0.06, 0.11) * max(n + 0.25, 0.0);
    }
    return c;
}
`;

const SKY_SHADER = {
    vertex: /* glsl */`
varying vec3 vDir;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vDir = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vDir;
uniform float pixel;
uniform float gain;
uniform float haze;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${SKY_GLSL}
void main() {
    #include <logdepthbuf_fragment>
    vec3 d = normalize(vDir + vec3(1e-7));
    gl_FragColor = vec4(cz_sky(d, 1.0 / max(pixel, 1.0), haze) * gain, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A sphere of the per-pixel sky around the camera; call place() every frame. */
export function starSky(th, gain) {
    const m = new THREE.ShaderMaterial({
        vertexShader: SKY_SHADER.vertex, fragmentShader: SKY_SHADER.fragment,
        uniforms: {pixel: th.u.pixel, gain: {value: gain || 1}, haze: {value: th.tier === 'low' ? 0 : 1}},
        side: THREE.BackSide, depthWrite: false, depthTest: false
    });
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 16), m);
    mesh.frustumCulled = false;
    mesh.renderOrder = -10;
    mesh.place = () => {
        const e = th.engine;
        mesh.position.copy(e.camera.position);
        mesh.scale.setScalar(Math.pow(10, e.logD) * 300);
    };
    return mesh;
}

const GRID = {
    vertex: /* glsl */`
uniform float t;
uniform vec4 bh;
uniform vec3 wm;
uniform float inner;
varying vec2 vXZ;
varying float vH;
varying float vR;
varying float vDent;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
${WAVE_GLSL}
void main() {
    vec3 p = position;
    float r = length(p.xz);
    vec2 w = cz_wave(t - r / ${f(C)});
    // The amplitude grows ∝ 1/a; on the sheet its range is squeezed (power 0.6) so the early waves stay visible.
    float h = pow(max(w.x, 1e-6), 0.6) * cos(w.y - 2.0 * cz_atan(p.z, p.x));
    float fall = smoothstep(inner * 1.1, inner * 2.6 + 6.0, r) * pow(40.0 / (r + 40.0), 0.35);
    float s2 = ${f(SOFT * SOFT)};
    vec2 d1 = p.xz - bh.xy, d2 = p.xz - bh.zw;
    float dent = wm.x / sqrt(dot(d1, d1) + s2) + wm.y / sqrt(dot(d2, d2) + s2) + wm.z / sqrt(r * r + s2);
    p.y = -${f(WELL)} * dent + ${f(WAVE)} * h * fall;
    vXZ = position.xz;
    vH = h * fall / 0.6;
    vR = r;
    vDent = dent;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform float fade;
varying vec2 vXZ;
varying float vH;
varying float vR;
varying float vDent;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
float cz_grid(vec2 p, float step, out float dens) {
    vec2 q = p / step;
    vec2 fw = max(fwidth(q), vec2(1e-5));
    vec2 g = abs(fract(q - 0.5) - 0.5) / fw;
    float m = min(g.x, g.y);
    dens = max(fw.x, fw.y);
    return clamp(1.0 - m, 0.0, 1.0) + 0.25 * exp(-m * m / 6.0);
}
void main() {
    #include <logdepthbuf_fragment>
    float d1, d2;
    float fine = cz_grid(vXZ, 2.5, d1) * (1.0 - smoothstep(0.08, 0.3, d1));
    float major = cz_grid(vXZ, 12.5, d2) * (1.0 - smoothstep(0.1, 0.4, d2));
    float h = clamp(vH, -1.5, 1.5);
    vec3 base = vec3(0.16, 0.36, 1.0);
    vec3 crest = vec3(0.6, 0.92, 1.0);
    vec3 trough = vec3(0.55, 0.28, 1.0);
    vec3 tint = mix(base, h > 0.0 ? crest : trough, clamp(abs(h) * 1.4, 0.0, 1.0));
    float lines = fine * 0.13 + major * 0.32;
    float glow = 1.0 + 1.3 * abs(h) + 0.5 * clamp(vDent * 1.5, 0.0, 1.0);
    vec3 c = tint * lines * glow + tint * (0.004 + 0.02 * abs(h));
    float edge = 1.0 - smoothstep(${f(GRID_R * 0.6)}, ${f(GRID_R)}, vR);
    gl_FragColor = vec4(c * edge * fade, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

const LENS = {
    vertex: /* glsl */`
uniform vec3 centre;
uniform float size;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec3 right = vec3(viewMatrix[0][0], viewMatrix[1][0], viewMatrix[2][0]);
    vec3 up = vec3(viewMatrix[0][1], viewMatrix[1][1], viewMatrix[2][1]);
    vWorld = centre + (right * position.x + up * position.y) * size;
    gl_Position = projectionMatrix * viewMatrix * vec4(vWorld, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform vec3 centre;
uniform float size;
uniform float rs;
uniform float pixel;
uniform float gain;
uniform float show;
uniform float ring;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${SKY_GLSL}
void main() {
    #include <logdepthbuf_fragment>
    vec3 off = vWorld - centre;
    float b = length(off);
    float bc = rs * ${f(SHADOW)};
    if (b > size) discard;
    vec3 d = normalize(vWorld - cameraPosition);
    vec3 e = off / max(b, 1e-6);
    // Light passing at impact parameter b is bent towards the hole; near the photon ring it winds round.
    float k = bc / max(b, bc);
    float alpha = 2.0 * rs / max(b, 1e-6) + 1.1 * cz_sq(cz_sq(k)) * cz_sq(k);
    vec3 src = normalize(d * cos(alpha) - e * sin(alpha));
    vec3 c = b < bc ? vec3(0.0) : cz_sky(src, 1.0 / max(pixel, 1.0), 0.0) * gain;
    float x = (b - bc) / (0.045 * bc);
    c += vec3(1.0, 0.78, 0.52) * ring * exp(-x * x) * (b < bc ? 0.0 : 1.0);
    c += vec3(1.0, 0.55, 0.25) * ring * 0.12 * exp(-max(b - bc, 0.0) / (0.5 * bc)) * (b < bc ? 0.0 : 1.0);
    float a = (1.0 - smoothstep(0.45, 1.0, b / size)) * show;
    gl_FragColor = vec4(c, a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A plot like LIGO's: vertices are given in clip space every frame; kind 1 is the rounded panel. */
const PLOT = {
    vertex: /* glsl */`
attribute vec4 tint;
attribute vec3 extra;
varying vec4 vTint;
varying vec3 vExtra;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vTint = tint;
    vExtra = extra;
    gl_Position = vec4(position.xy, 0.0, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec4 vTint;
varying vec3 vExtra;
uniform vec2 panelHalf;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec4 c = vTint;
    if (vExtra.z > 0.5) {
        // Rounded corners of the panel.
        vec2 q = max(abs(vExtra.xy) - (panelHalf - 10.0), vec2(0.0));
        c.a *= 1.0 - smoothstep(9.0, 10.0, length(q));
    }
    gl_FragColor = c;
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

const PLOT_N = 700;            // samples of the strain
const PLOT_SPAN = 0.22;        // seconds in the window
const TRAIL = 160;             // points of each trail

export default class Merger {
    constructor(theatre) {
        this.th = theatre;
        this.table = timeline();
        this.duration = (this.table.length - 1) * DP;
        this.camera = {log: 1.5, min: 0.6, max: 3.0, dir: [0.2, 0.85, 1]};
        this.bloom = 0.75;
        this.unit = UNIT;
        this.orb = [0, 0];
        this.w = [0, 0];
        this.target = new THREE.Vector3(0, -2, 0);
        this.bhPos = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
        this.v = new THREE.Vector3();
        this.corner = new THREE.Vector3();
    }

    async build() {
        const th = this.th;
        this.sky = starSky(th, 0.9);
        th.scene.add(this.sky);

        // The sheet: rings dense in the middle (the dents) and even further out (the waves).
        const segs = byTier(th, [128, 192, 256]), dMax = byTier(th, [4.5, 3.0, 2.2]);
        const radii = [0.35];
        while (radii[radii.length - 1] < GRID_R) {
            const r = radii[radii.length - 1];
            radii.push(Math.min(GRID_R, r + Math.min(0.055 * r + 0.08, dMax)));
        }
        const nv = 1 + radii.length * segs, pos = new Float32Array(nv * 3), idx = [];
        for (let i = 0; i < radii.length; i++) {
            for (let j = 0; j < segs; j++) {
                const a = j / segs * Math.PI * 2, k = 1 + i * segs + j;
                pos[k * 3] = radii[i] * Math.cos(a);
                pos[k * 3 + 2] = radii[i] * Math.sin(a);
            }
        }
        for (let j = 0; j < segs; j++) idx.push(0, 1 + (j + 1) % segs, 1 + j);
        for (let i = 0; i + 1 < radii.length; i++) {
            for (let j = 0; j < segs; j++) {
                const a = 1 + i * segs + j, b = 1 + i * segs + (j + 1) % segs, c = a + segs, d = b + segs;
                idx.push(a, b, c, b, d, c);
            }
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        g.setIndex(idx);
        this.gridU = {
            t: {value: T0}, bh: {value: new THREE.Vector4()}, wm: {value: new THREE.Vector3()},
            inner: {value: 10}, fade: {value: 1}
        };
        const gm = new THREE.ShaderMaterial({
            vertexShader: GRID.vertex, fragmentShader: GRID.fragment, uniforms: this.gridU,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
        });
        this.grid = new THREE.Mesh(g, gm);
        this.grid.frustumCulled = false;
        this.grid.renderOrder = 2;
        th.scene.add(this.grid);

        // The holes: black spheres the size of their shadows (they hide what is behind) and a lens around each.
        const sg = new THREE.SphereGeometry(1, 48, 32);
        const black = new THREE.MeshBasicMaterial({color: 0x000000});
        this.holes = [0, 1, 2].map(() => {
            const m = new THREE.Mesh(sg, black);
            m.renderOrder = 0;
            th.scene.add(m);
            return m;
        });
        const quad = new THREE.PlaneGeometry(2, 2);
        this.lenses = [0, 1, 2].map((i) => {
            const u = {
                centre: {value: new THREE.Vector3()}, size: {value: RS[i] * SHADOW * 4.5}, rs: {value: RS[i]},
                pixel: th.u.pixel, gain: {value: 0.9}, show: {value: 1}, ring: {value: 1.6}
            };
            const m = new THREE.Mesh(quad, new THREE.ShaderMaterial({
                vertexShader: LENS.vertex, fragmentShader: LENS.fragment, uniforms: u,
                transparent: true, depthWrite: false
            }));
            m.frustumCulled = false;
            m.renderOrder = 1;
            th.scene.add(m);
            return m;
        });

        // Trails of the last turn of both holes.
        {
            const tg = new THREE.BufferGeometry();
            this.trailPos = new Float32Array(TRAIL * 2 * 2 * 3);
            const tc = new Float32Array(TRAIL * 2 * 2 * 3);
            const pa = new THREE.BufferAttribute(this.trailPos, 3);
            pa.setUsage(THREE.DynamicDrawUsage);
            tg.setAttribute('position', pa);
            tg.setAttribute('color', new THREE.BufferAttribute(tc, 3));
            this.trailCol = tc;
            for (let h = 0; h < 2; h++) {
                for (let i = 0; i < TRAIL; i++) {
                    for (let e = 0; e < 2; e++) {
                        const q = ((h * TRAIL + i) * 2 + e) * 3, kk = 1 - (i + e) / TRAIL, w = 0.5 * kk * kk;
                        tc.set(h === 0 ? [w, w * 0.75, w * 0.5] : [w * 0.6, w * 0.75, w], q);
                    }
                }
            }
            this.trail = new THREE.LineSegments(tg, new THREE.LineBasicMaterial({
                vertexColors: true, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
            }));
            this.trail.frustumCulled = false;
            this.trail.renderOrder = 3;
            th.scene.add(this.trail);
        }

        // The strain plot.
        {
            const n = PLOT_N * 2 + 4 + 4;
            const pg = new THREE.BufferGeometry();
            this.plotPos = new Float32Array(n * 3);
            this.plotTint = new Float32Array(n * 4);
            this.plotExtra = new Float32Array(n * 3);
            const a = new THREE.BufferAttribute(this.plotPos, 3);
            a.setUsage(THREE.DynamicDrawUsage);
            const b = new THREE.BufferAttribute(this.plotTint, 4);
            b.setUsage(THREE.DynamicDrawUsage);
            const c = new THREE.BufferAttribute(this.plotExtra, 3);
            c.setUsage(THREE.DynamicDrawUsage);
            pg.setAttribute('position', a);
            pg.setAttribute('tint', b);
            pg.setAttribute('extra', c);
            const index = [];
            // Panel (vertices 0–3) first, then the zero line (4–7), then the curve.
            index.push(0, 1, 2, 2, 1, 3, 4, 5, 6, 6, 5, 7);
            for (let i = 0; i + 1 < PLOT_N; i++) {
                const p = 8 + i * 2;
                index.push(p, p + 1, p + 2, p + 2, p + 1, p + 3);
            }
            pg.setIndex(index);
            this.plot = new THREE.Mesh(pg, new THREE.ShaderMaterial({
                vertexShader: PLOT.vertex, fragmentShader: PLOT.fragment,
                uniforms: {panelHalf: {value: new THREE.Vector2()}},
                transparent: true, depthWrite: false, depthTest: false
            }));
            this.plot.frustumCulled = false;
            this.plot.renderOrder = 50;
            th.scene.add(this.plot);
            this.plotBox = [0, 0, 1, 1];
            this.samples = new Float32Array(PLOT_N * 2);
        }
    }

    /** Model time at playback second p. */
    time(p) {
        const n = this.table.length, s = Math.max(0, Math.min(n - 1, p / DP)), i = Math.min(Math.floor(s), n - 2);
        return this.table[i] + (this.table[i + 1] - this.table[i]) * (s - i);
    }

    /** Depth of the sheet at (x, z) from the dents alone (as in the shader). */
    dent(x, z, b, w) {
        const s2 = SOFT * SOFT;
        const d1 = (x - b[0]) ** 2 + (z - b[1]) ** 2, d2 = (x - b[2]) ** 2 + (z - b[3]) ** 2, d3 = x * x + z * z;
        return -WELL * (w[0] / Math.sqrt(d1 + s2) + w[1] / Math.sqrt(d2 + s2) + w[2] / Math.sqrt(d3 + s2));
    }

    update(p) {
        const t = this.time(p);
        this.t = t;
        const o = orbit(t, this.orb), a = o[0], phi = o[1];
        const c = Math.cos(phi), s = Math.sin(phi);
        const r1 = M2 / MT * a, r2 = M1 / MT * a;
        // The common horizon forms during the plunge; the two holes vanish inside it.
        const merged = smooth(0.00005, 0.0006, t);
        const two = 1 - smooth(0.0002, 0.0009, t);
        const b = [-r1 * c, -r1 * s, r2 * c, r2 * s];
        const wm = [M1 / MT * (1 - merged), M2 / MT * (1 - merged), MF / MT * merged];
        this.gridU.t.value = t;
        this.gridU.bh.value.set(b[0], b[1], b[2], b[3]);
        this.gridU.wm.value.set(wm[0], wm[1], wm[2]);
        this.gridU.inner.value = Math.max(a, RS[2] * SHADOW * merged, 3);

        const lift = (i) => RS[i] * SHADOW * 0.35;
        this.bhPos[0].set(b[0], this.dent(b[0], b[1], b, wm) + lift(0), b[1]);
        this.bhPos[1].set(b[2], this.dent(b[2], b[3], b, wm) + lift(1), b[3]);
        this.bhPos[2].set(0, this.dent(0, 0, b, wm) + lift(2), 0);
        const ring = t < 0 ? 0 : Math.exp(-t / TD) * smooth(0, 0.0004, t);
        const psi = wave(t, this.w)[1];
        for (let i = 0; i < 3; i++) {
            const show = i < 2 ? two : merged;
            const h = this.holes[i], L = this.lenses[i];
            const R = RS[i] * SHADOW * (i < 2 ? 0.55 + 0.45 * two : 0.75 + 0.25 * merged);
            h.visible = L.visible = show > 0.01;
            h.position.copy(this.bhPos[i]);
            h.scale.setScalar(R);
            if (i === 2) {
                // The young horizon rings: an oval that turns with half the frequency of the wave and calms down.
                const e = 0.22 * ring;
                h.scale.set(R * (1 + e), R * (1 - 0.3 * e), R * (1 - e));
                h.rotation.y = -psi / 2;
            }
            L.material.uniforms.centre.value.copy(this.bhPos[i]);
            L.material.uniforms.rs.value = R / SHADOW;
            L.material.uniforms.size.value = R * 4.5;
            L.material.uniforms.show.value = show;
            L.material.uniforms.ring.value = 1.4 + 2.5 * (i === 2 ? ring : 0);
        }
        this.sky.place();
        this.trails(t, two);
        this.drawPlot(t);
        return this.target;
    }

    /** The paths of the last turns behind each hole. */
    trails(t, two) {
        const out = this.trailPos, o = [0, 0], b = [0, 0, 0, 0], wm = [M1 / MT, M2 / MT, 0];
        const tt = Math.min(t, 0);
        const omega = Math.pow(KQ * (TAU_M - tt) / MS, -3 / 8) / MS;
        const span = Math.min(1.2 * 2 * Math.PI / omega, tt - T0);
        let k = 0;
        for (let h = 0; h < 2; h++) {
            let px = 0, py = 0, pz = 0;
            for (let i = 0; i <= TRAIL; i++) {
                orbit(tt - span * i / TRAIL, o);
                const c = Math.cos(o[1]), s = Math.sin(o[1]), r1 = M2 / MT * o[0], r2 = M1 / MT * o[0];
                b[0] = -r1 * c; b[1] = -r1 * s; b[2] = r2 * c; b[3] = r2 * s;
                const x = b[h * 2], z = b[h * 2 + 1], y = this.dent(x, z, b, wm) + 0.1;
                if (i > 0) {
                    out[k] = px; out[k + 1] = py; out[k + 2] = pz;
                    out[k + 3] = x; out[k + 4] = y; out[k + 5] = z;
                    k += 6;
                }
                px = x; py = y; pz = z;
            }
        }
        this.trail.material.opacity = two;
        this.trail.visible = two > 0.01;
        this.trail.geometry.attributes.position.needsUpdate = true;
    }

    /** The strain at the detector: a window of PLOT_SPAN seconds ending now, frozen after the ringdown. */
    drawPlot(t) {
        const e = this.th.engine, W = e.width || 1, H = e.height || 1;
        const portrait = W < H;
        // The box in clip space: bottom right on a wide screen, above the controls on a phone.
        const box = portrait ? [-0.88, -0.655, 1.76, 0.19] : [0.24, -0.93, 0.7, 0.33];
        if (!portrait && W < 900) { box[0] = -0.1; box[2] = 1.04; }
        this.plotBox = box;
        const end = Math.min(t, 0.03), start = end - PLOT_SPAN;
        const pos = this.plotPos, tint = this.plotTint, ex = this.plotExtra, w = this.w;
        const pxX = 2 / W, pxY = 2 / H;
        // Panel: extra.xy is the offset from its centre in pixels, for the rounded corners.
        const pad = [10 * pxX, 10 * pxY];
        const x0 = box[0] - pad[0], y0 = box[1] - pad[1], x1 = box[0] + box[2] + pad[0], y1 = box[1] + box[3] + pad[1];
        const hw = (x1 - x0) / pxX / 2, hh = (y1 - y0) / pxY / 2;
        [[x0, y0], [x1, y0], [x0, y1], [x1, y1]].forEach((cc, i) => {
            pos.set([cc[0], cc[1], 0], i * 3);
            tint.set([0.0, 0.01, 0.03, 0.55], i * 4);
            ex.set([(i % 2 ? 1 : -1) * hw, (i < 2 ? -1 : 1) * hh, 1], i * 3);
        });
        this.plot.material.uniforms.panelHalf.value.set(hw, hh);
        // Zero line.
        const ym = box[1] + box[3] / 2, lw = 0.6 * pxY;
        const xe = box[0] + box[2];
        [[box[0], ym - lw], [xe, ym - lw], [box[0], ym + lw], [xe, ym + lw]].forEach((cc, i) => {
            pos.set([cc[0], cc[1], 0], (4 + i) * 3);
            tint.set([0.35, 0.45, 0.6, 0.35], (4 + i) * 4);
            ex.set([0, 0, 0], (4 + i) * 3);
        });
        // The curve: a ribbon 2 px wide.
        const smp = this.samples;
        for (let i = 0; i < PLOT_N; i++) {
            const ti = start + (end - start) * i / (PLOT_N - 1);
            wave(ti, w);
            const hv = ti < T0 - 0.3 ? 0 : w[0] * Math.cos(w[1]);
            smp[i * 2] = box[0] + box[2] * i / (PLOT_N - 1);
            smp[i * 2 + 1] = ym + box[3] * 0.4 * hv / 1.25;
        }
        const half = 1.1;
        for (let i = 0; i < PLOT_N; i++) {
            const a = Math.max(0, i - 1), b = Math.min(PLOT_N - 1, i + 1);
            let dx = (smp[b * 2] - smp[a * 2]) / pxX, dy = (smp[b * 2 + 1] - smp[a * 2 + 1]) / pxY;
            const l = Math.hypot(dx, dy) || 1;
            dx /= l; dy /= l;
            const nx = -dy * half * pxX, ny = dx * half * pxY;
            const k = 8 + i * 2, head = Math.exp(-(PLOT_N - 1 - i) / 25) * (t <= 0.03 ? 1 : 0);
            const g = 0.55 + 0.45 * i / PLOT_N;
            pos.set([smp[i * 2] + nx, smp[i * 2 + 1] + ny, 0, smp[i * 2] - nx, smp[i * 2 + 1] - ny, 0], k * 3);
            const col = [0.45 * g + head, 0.8 * g + head * 0.6, 1.0 * g + head * 0.3, 1];
            tint.set(col, k * 4);
            tint.set(col, (k + 1) * 4);
            ex.set([0, 0, 0, 0, 0, 0], k * 3);
        }
        const gg = this.plot.geometry.attributes;
        gg.position.needsUpdate = gg.tint.needsUpdate = gg.extra.needsUpdate = true;
        this.plot.visible = true;
    }

    autoLog() {
        const t = this.t === undefined ? T0 : this.t, e = this.th.engine;
        // A phone held upright sees less across: step back.
        const tall = e.width < e.height ? 0.22 : 0;
        if (t < 0) {
            const k = smooth(T0, -0.75, t), m = smooth(-0.12, -0.004, t);
            return 1.45 + 0.65 * k - 0.35 * m + tall;
        }
        return Math.max(1.75, Math.min(2.72, Math.log10(Math.max(1, 1.3 * C * t)))) + tall;
    }

    clock(p) {
        const t = this.time(p), a = Math.abs(t);
        const digits = a >= 0.1 ? 2 : a >= 0.01 ? 3 : 4;
        const text = this.th.num(a, digits);
        const sign = a < 5e-5 ? '' : t < 0 ? '−' : '+';
        return sign + (a < 5e-5 ? '0' : text) + '\u00a0' + this.th.s.scen.sec;
    }

    rate(speed, p) {
        const slow = 1 / (rateAt(this.time(p)) * speed);
        const n = slow >= 100 ? Math.round(slow / 10) * 10 : slow >= 10 ? Math.round(slow) : Math.round(slow * 10) / 10;
        const text = this.th.num(n);
        if (this.th.lang === 'ky') return text + ' эсе жай';
        return 'в ' + text + ' ' + window.Cosmos.core.plural(n, ['раз', 'раза', 'раз']) + ' медленнее';
    }

    stage(p) {
        const t = this.time(p);
        let i = 0;
        while (i + 1 < STAGE_T.length && STAGE_T[i + 1] <= t) i++;
        return i;
    }

    labels(p) {
        const ky = this.th.lang === 'ky', t = this.time(p), out = [];
        const sun = ky ? ' Күн массасы' : ' масс Солнца';
        if (t < 0.0002) {
            this.v.copy(this.bhPos[0]).y += RS[0] * SHADOW * 1.3;
            out.push({pos: this.v.clone(), text: M1 + sun});
            const w = this.bhPos[1].clone();
            w.y += RS[1] * SHADOW * 1.3;
            out.push({pos: w, text: M2 + sun});
        } else {
            const w = this.bhPos[2].clone();
            w.y += RS[2] * SHADOW * 1.3;
            out.push({pos: w, text: MF + sun});
        }
        // The caption of the plot at the top left of its panel.
        const b = this.plotBox, cam = this.th.engine.camera;
        this.corner.set(b[0] - 0.01, b[1] + b[3] + 0.02, 0.5).unproject(cam);
        out.push({pos: this.corner.clone(), text: ky ? 'LIGO сигналы' : 'Сигнал LIGO'});
        return out;
    }
}
