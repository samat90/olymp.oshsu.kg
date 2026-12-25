/* «Код Вселенной», scenario: the expansion of the Universe. Units: megaparsecs of physical length, years of time.
 *
 * Standard ΛCDM with the Planck 2018 parameters: H0 = 67.7 km/s/Mpc, Ωm = 0.31, ΩΛ = 0.69, radiation Ωr = 9.1e-5
 * (photons and neutrinos). The scale factor a(t) comes from the Friedmann equation H(a) = H0·sqrt(Ωr/a⁴ + Ωm/a³ + ΩΛ),
 * integrated once into a table t(a) and inverted; late on it is a(t) = (Ωm/ΩΛ)^(1/3)·sinh^(2/3)(1.5·sqrt(ΩΛ)·H0·t),
 * the age today comes out as 13.8 billion years and the comoving horizon as 46 billion light-years (93 across).
 * The temperature of the radiation is T = 2.7255 K / a: about 10¹⁰ K at one second, 3000 K at 380 000 years, when
 * the plasma becomes neutral gas and lets the light go (the relic radiation, CMB).
 *
 * A comoving cube of 300 Mpc (almost a billion light-years today) is drawn at its physical size a·L; the camera
 * backs away slower than the cube grows, so the cube visibly expands and the ruler shows the true scale.
 * Structure grows as in the Zel'dovich approximation: every particle moves from its initial (almost uniform) position
 * q towards its place on a precomputed cosmic web (nodes, filaments between near nodes, walls, field) as
 * x = q + c·(web − q), with c a power of the linear growth factor D(a) (Carroll, Press & Turner 1992). Galaxies light
 * up at their formation time, earliest in the nodes (first stars at 150–200 million years), and redden as their
 * stars age; ionised bubbles around the first galaxies grow and merge by about one billion years (reionisation).
 * Positions are computed in the vertex shader from uniforms, so any moment can be shown at once.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE, LINES} from '../shaders.js';
import {random, gauss, byTier, stageAt, smooth} from '../theatre.js';

const H0 = 67.7 / 3.0857e19 * 3.15576e7;   // 1/year
const OM = 0.31, OR = 9.1e-5, OL = 0.69 - 9.1e-5;
const T_CMB = 2.7255;
const L = 300;                              // side of the comoving cube, Mpc
const MPC = 3.0857e22;
const YEAR = 3.15576e7;
const AGE = 13.79e9;
const LOG_REC = Math.log10(3.8e5);

// Playback seconds → log10 of the age in years: the first seconds and the long late ages go fast.
const KEYS = [[0, Math.log10(1 / YEAR)], [4, Math.log10(180 / YEAR)], [9, 4], [13, LOG_REC], [19, Math.log10(5e6)],
              [25, Math.log10(1.5e8)], [33, 9], [44, Math.log10(7.63e9)], [60, Math.log10(AGE)], [67, Math.log10(AGE)]];
const STARTS = [0, 4.5, 12.4, 18.5, 24.2, 33, 43.3, 59.5];

export const stages = [
    {ru: 'Первая секунда: всё заполняет плазма в 10 млрд градусов. За первые 3 минуты рождаются ядра гелия — ' +
         'четверть массы вещества.',
     ky: 'Биринчи секунда: баарын 10 млрд градус ысык плазма толтурат. Алгачкы 3 мүнөттө гелий ядролору пайда ' +
         'болот — заттын массасынын төрттөн бири.'},
    {ru: 'Вселенная расширяется и остывает. Свет не может пройти сквозь горячую плазму: вокруг лишь сияющий туман.',
     ky: 'Аалам кеңейип, муздап баратат. Жарык ысык плазмадан өтө албайт: айланада жаркыраган туман ' +
         'гана.'},
    {ru: '380 тыс. лет, 3000 К: электроны соединяются с ядрами, и Вселенная становится прозрачной. Этот свет — ' +
         'реликтовое излучение.',
     ky: '380 миң жыл, 3000 К: электрондор ядролор менен биригип, Аалам тунук болуп калат. Бул жарык — реликттик ' +
         'нурлануу.'},
    {ru: 'Тёмные века: звёзд ещё нет. Тяготение тёмной материи стягивает газ в нити и узлы — растёт космическая ' +
         'паутина.',
     ky: 'Караңгы доор: жылдыздар азырынча жок. Караңгы материянын тартылуусу газды жиптерге жана түйүндөргө ' +
         'чогултат — космостук желе өсөт.'},
    {ru: '150–200 млн лет: вспыхивают первые звёзды. Их ультрафиолет снова ионизирует газ — пузыри растут и к 1 млрд ' +
         'лет сливаются.',
     ky: '150–200 млн жыл: алгачкы жылдыздар жанат. Алардын ультрафиолет нуру газды кайра иондоштурат — көбүкчөлөр ' +
         'өсүп, 1 млрд жылга чейин биригет.'},
    {ru: 'Галактики растут вдоль нитей паутины, в узлах собираются скопления. Расстояния между ними растут: ' +
         'пространство расширяется.',
     ky: 'Галактикалар желенин жиптери боюнча өсөт, түйүндөрдө топтомдор чогулат. Алардын ортосундагы аралык чоңоёт: ' +
         'мейкиндик кеңейүүдө.'},
    {ru: 'Около 6 млрд лет назад тёмная энергия взяла верх над тяготением вещества: расширение начало ускоряться.',
     ky: 'Болжол менен 6 млрд жыл мурун караңгы энергия заттын тартылуусунан күчтүү болуп калды: кеңейүү ылдамдай ' +
         'баштады.'},
    {ru: 'Сегодня: 13,8 млрд лет. Реликтовое излучение остыло до 2,7 К. Наблюдаемая Вселенная — 93 млрд световых лет ' +
         'в поперечнике.',
     ky: 'Бүгүн: 13,8 млрд жыл. Реликттик нурлануу 2,7 К чейин муздады. Байкалуучу Ааламдын туурасы — 93 млрд жарык ' +
         'жылы.'}
];

export const note = {
    ru: 'Модель ΛCDM, параметры Planck 2018: H₀ = 67,7 км/с/Мпк, Ωm = 0,31, ΩΛ = 0,69. Космическая паутина — условная.',
    ky: 'ΛCDM модели, Planck 2018 параметрлери: H₀ = 67,7 км/с/Мпк, Ωm = 0,31, ΩΛ = 0,69. Космостук желе шарттуу.'
};

function logAgeAt(p) {
    for (let i = 1; i < KEYS.length; i++) {
        const a = KEYS[i - 1], b = KEYS[i];
        if (p <= b[0]) return a[1] + (b[1] - a[1]) * (p - a[0]) / (b[0] - a[0]);
    }
    return KEYS[KEYS.length - 1][1];
}

/** Years of model time per playback second at p. */
function rateAt(p) {
    for (let i = 1; i < KEYS.length; i++) {
        const a = KEYS[i - 1], b = KEYS[i];
        if (p < b[0]) return Math.pow(10, logAgeAt(p)) * Math.LN10 * (b[1] - a[1]) / (b[0] - a[0]);
    }
    return 0;
}

/** The Friedmann equation integrated over ln a: a table of the age t(a), inverted by bisection. */
class Cosmology {
    constructor() {
        const n = 3000, l0 = -30, l1 = Math.log(1.05);
        const E = (a) => Math.sqrt(OR / (a * a * a * a) + OM / (a * a * a) + OL);
        const f = (l) => 1 / (H0 * E(Math.exp(l)));
        this.l0 = l0;
        this.step = (l1 - l0) / n;
        this.t = new Float64Array(n + 1);
        // Deep in the radiation era a ∝ t^(1/2): t = a² / (2·H0·sqrt(Ωr)).
        let t = Math.exp(2 * l0) / (2 * H0 * Math.sqrt(OR));
        this.t[0] = t;
        for (let i = 1; i <= n; i++) {
            const la = l0 + (i - 1) * this.step, lb = la + this.step;
            t += this.step * (f(la) + 4 * f((la + lb) / 2) + f(lb)) / 6;
            this.t[i] = t;
        }
        // Normalise so that a = 1 exactly at the age of 13.79 billion years (the integral gives 13.79 already).
        this.scale = AGE / this.ageOf(1);
    }

    ageOf(a) {
        const s = (Math.log(a) - this.l0) / this.step, i = Math.max(0, Math.min(this.t.length - 2, Math.floor(s)));
        return this.t[i] + (this.t[i + 1] - this.t[i]) * (s - i);
    }

    /** The scale factor at an age in years. */
    a(years) {
        const t = years / (this.scale || 1), tab = this.t;
        if (t <= tab[0]) return Math.exp(this.l0) * Math.sqrt(t / tab[0]);
        let lo = 0, hi = tab.length - 1;
        if (t >= tab[hi]) return Math.exp(this.l0 + hi * this.step);
        while (hi - lo > 1) {
            const m = (lo + hi) >> 1;
            if (tab[m] <= t) lo = m; else hi = m;
        }
        const u = (t - tab[lo]) / (tab[hi] - tab[lo]);
        return Math.exp(this.l0 + (lo + u) * this.step);
    }

    /** Linear growth factor D(a) = a·g(a)/g(1) with the fit of Carroll, Press & Turner. */
    growth(a) {
        const g = (x) => {
            const e2 = OR / (x * x * x * x) + OM / (x * x * x) + OL;
            const om = OM / (x * x * x) / e2, ol = OL / e2;
            return 2.5 * om / (Math.pow(om, 4 / 7) - ol + (1 + om / 2) * (1 + ol / 70));
        };
        return a * g(a) / g(1);
    }
}

/** Colour of a black body (Tanner Helland's fit, sRGB) into a THREE.Color in linear light. */
function blackbody(T, out) {
    const t = Math.max(1000, Math.min(40000, T)) / 100;
    const c = (v) => Math.max(0, Math.min(1, v));
    const r = t <= 66 ? 1 : c(1.292936186 * Math.pow(t - 60, -0.1332047592));
    const g = t <= 66 ? c(0.3900815788 * Math.log(t) - 0.6318414438) : c(1.129890861 * Math.pow(t - 60, -0.0755148492));
    const b = t >= 66 ? 1 : t <= 19 ? 0 : c(0.5432067891 * Math.log(t - 10) - 1.19625408914);
    return out.setRGB(r, g, b, THREE.SRGBColorSpace);
}

// ---------------------------------------------------------------- shaders

/** Galaxies, gas and haze: position from the comoving start, the web place, a(t) and the clustering factor. */
const MATTER_VERTEX = /* glsl */`
attribute vec3 web;
attribute vec4 info;     // formation age (Gyr), elliptical (0/1), size factor, seed
uniform float pixel;
uniform float maxSize;
uniform float uA;
uniform float uClust;
uniform float uT;
uniform float uSize;
uniform float uGain;
uniform float uSpark;
uniform vec3 uGas;
uniform vec3 uHaze;
varying vec3 vColor;
varying float vAlpha;
varying vec3 vShape;
varying float vPx;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec3 x = mix(position, web, uClust) * uA;
    vec4 mv = modelViewMatrix * vec4(x, 1.0);
    float d = max(-mv.z, 1e-30);
    float age = uT - info.x;
    float born = smoothstep(0.0, 0.08, age);
#ifdef HAZE
    float size = uSize * uA * (0.7 + 0.6 * info.z);
    vec3 color = uHaze * (0.55 + 0.9 * born);
    vShape = vec3(0.0, 1.0, 1.0);
#else
    // Young galaxies are blue (hot massive stars), old ones yellow-red; ellipticals redden early.
    float ell = info.y;
    float redden = clamp(smoothstep(0.2, 5.0, age) * (0.7 + 0.3 * ell) + ell * 0.45 * smoothstep(0.0, 1.5, age),
                         0.0, 1.0);
    vec3 young = vec3(0.38, 0.55, 1.0);
    vec3 mid = vec3(1.0, 0.9, 0.75);
    vec3 old = vec3(1.0, 0.55, 0.3);
    vec3 col = redden < 0.5 ? mix(young, mid, redden * 2.0) : mix(mid, old, redden * 2.0 - 1.0);
    float lum = born * (0.35 + 0.65 * smoothstep(0.0, 3.0, age)) * info.z;
    // The first stars: very massive, short-lived, a bright blue flash in the earliest galaxies.
    float flash = uSpark * step(0.0, age) * exp(-max(age, 0.0) / 0.05) * (1.0 - smoothstep(0.25, 0.6, info.x));
    col = mix(col, vec3(0.75, 0.85, 1.0), clamp(flash, 0.0, 1.0));
    float size = uSize * uA * info.z * (0.7 + 0.3 * born + 0.8 * flash);
    vec3 color = col * (lum + 5.0 * flash) * uGain + uGas * (1.0 - born);
    float tilt = 0.25 + 0.75 * fract(info.w * 37.7);
    vShape = vec3(info.w * 6.2831853, ell > 0.5 ? 0.6 + 0.4 * tilt : tilt, ell);
#endif
    float px = size * pixel / d;
    float shown = clamp(px, 1.5, maxSize);
    vAlpha = clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    vColor = color;
    vPx = shown;
    gl_PointSize = shown;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const MATTER_FRAGMENT = /* glsl */`
varying vec3 vColor;
varying float vAlpha;
varying vec3 vShape;
varying float vPx;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
#ifdef HAZE
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float g = exp(-r2 * 3.2) * (1.0 - r2);
#else
    // A tilted disc (spiral) or a smooth ellipse (elliptical) inside the sprite.
    float cs = cos(vShape.x), sn = sin(vShape.x);
    vec2 e = vec2(cs * c.x + sn * c.y, (-sn * c.x + cs * c.y) / max(vShape.y, 0.2));
    float r2 = dot(e, e);
    if (r2 > 1.0) discard;
    float core = exp(-r2 * 14.0);
    float disc = exp(-r2 * 4.0) * (1.0 - r2);
    float arms = 1.0;
#ifndef LOW
    if (vShape.z < 0.5 && vPx > 6.0) {
        float r = sqrt(max(r2, 1e-6));
        arms = 0.55 + 0.45 * cos(2.0 * cz_atan(e.y, e.x) - 6.0 * log(r + 0.08));
    }
#endif
    float g = core * 1.3 + disc * arms * (vShape.z > 0.5 ? 0.9 : 0.7);
#endif
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

/** Ionised bubbles around the first galaxies: soft spheres with a brighter ionisation front. */
const BUBBLE_VERTEX = /* glsl */`
attribute vec3 web;
attribute vec4 info;     // formation age (Gyr), largest comoving radius (Mpc), -, seed
uniform float pixel;
uniform float maxSize;
uniform float uA;
uniform float uClust;
uniform float uT;
uniform float uFade;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec3 x = mix(position, web, uClust) * uA;
    vec4 mv = modelViewMatrix * vec4(x, 1.0);
    float d = max(-mv.z, 1e-30);
    float grow = clamp((uT - info.x) / max(1.0 - info.x, 0.05), 0.0, 1.0);
    float radius = info.y * (0.1 + 0.9 * sqrt(grow)) * uA * step(info.x, uT);
    float px = 2.0 * radius * pixel / d;
    float shown = clamp(px, 1.0, maxSize);
    vAlpha = uFade * step(info.x, uT) * clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    gl_PointSize = shown;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const BUBBLE_FRAGMENT = /* glsl */`
uniform vec3 uColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float r = sqrt(r2);
    float g = 0.4 * (1.0 - r2) + 0.45 * exp(-cz_sq((r - 0.8) / 0.17));
    gl_FragColor = vec4(uColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

/** The sky all round: the glowing plasma before 380 000 years, then the relic radiation on the last surface. */
const SKY_VERTEX = /* glsl */`
varying vec3 vDir;
varying vec3 vView;
varying vec2 vProj;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vDir = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vView = mv.xyz;
    vProj = vec2(projectionMatrix[0][0], projectionMatrix[1][1]);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const SKY_FRAGMENT = /* glsl */`
varying vec3 vDir;
varying vec3 vView;
varying vec2 vProj;
uniform sampler2D map;
uniform float hasMap;
uniform vec3 uColor;
uniform float uBright;
uniform float uFog;
uniform float uFlow;
uniform float uPlanck;
uniform vec2 uTexel;
uniform float uAmp;
uniform vec3 uEdge;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
// Cubic B-spline filtering from four bilinear taps: the map stays smooth when the sky is seen magnified.
vec3 cz_smoothMap(vec2 uv) {
    vec2 st = uv / uTexel - 0.5;
    vec2 i = floor(st);
    vec2 f = st - i;
    vec2 f2 = f * f, f3 = f2 * f;
    vec2 w0 = (1.0 - 3.0 * f + 3.0 * f2 - f3) / 6.0;
    vec2 w1 = (4.0 - 6.0 * f2 + 3.0 * f3) / 6.0;
    vec2 w2 = (1.0 + 3.0 * f + 3.0 * f2 - 3.0 * f3) / 6.0;
    vec2 w3 = f3 / 6.0;
    vec2 s0 = w0 + w1, s1 = w2 + w3;
    vec2 c0 = (i - 0.5 + w1 / max(s0, 1e-4)) * uTexel;
    vec2 c1 = (i + 1.5 + w3 / max(s1, 1e-4)) * uTexel;
    return (texture2D(map, vec2(c0.x, c0.y)).rgb * s0.x + texture2D(map, vec2(c1.x, c0.y)).rgb * s1.x) * s0.y +
           (texture2D(map, vec2(c0.x, c1.y)).rgb * s0.x + texture2D(map, vec2(c1.x, c1.y)).rgb * s1.x) * s1.y;
}
void main() {
    #include <logdepthbuf_fragment>
    vec3 color = vec3(0.0);
    if (uBright + uPlanck > 1e-4) {
        vec3 d = normalize(vDir);
        vec3 m = vec3(0.5);
        float f = 0.0;
        if (uFog < 0.999) {
            if (hasMap > 0.5) {
                vec2 uv = vec2(cz_atan(d.z, d.x) / 6.2831853 + 0.5, asin(clamp(d.y, -1.0, 1.0)) / 3.14159265 + 0.5);
                m = cz_smoothMap(uv);
                // Planck's colours: red is warmer, blue colder (differences of 1/100 000, here enlarged).
                f = clamp((m.r - m.b) * 1.2, -1.0, 1.0);
            } else f = cz_noise(d * 9.0) * 1.6;
        }
        if (uFog > 0.001) {
            // The opaque plasma: a boiling glow with no depth.
            float n = cz_fbm(d * 3.0 + vec3(0.0, uFlow, uFlow * 0.7)) + 0.35 * cz_noise(d * 11.0 - vec3(uFlow * 1.3));
            f = mix(f, n * 1.5, uFog);
        }
        // Inside the fireball: whiter and brighter ahead, deeper orange towards the edges of the view.
        // Distance from the centre of the screen (1 at its edges), whatever the shape of the screen.
        float back = max(-vView.z, 1e-20);
        float r = vView.z < 0.0 ? length(vView.xy * vProj / back) : 3.0;
        float ahead = uFog * (1.0 - smoothstep(0.0, 0.9, r));
        vec3 base = mix(uColor, mix(uEdge, uColor, 1.0 - smoothstep(0.1, 1.1, r)), uFog);
        color = base * uBright * max(1.0 + uAmp * f, 0.05) * (1.0 - 0.25 * uFog + 0.4 * ahead);
        // Hot spots of the plasma burn whiter.
        color += vec3(1.0, 0.92, 0.8) * uBright * (0.2 * uFog * cz_sq(max(f, 0.0)) + 0.12 * ahead * ahead);
        color += m * uPlanck;
    }
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

// ---------------------------------------------------------------- the web

/** Nodes, filaments between near nodes, walls and field: comoving places (Mpc) and the matching start positions. */
function makeWeb(count, rand) {
    const half = L / 2;
    const nodes = [];
    for (let tries = 0; nodes.length < 64 && tries < 6000; tries++) {
        const p = [(rand() - 0.5) * L * 0.96, (rand() - 0.5) * L * 0.96, (rand() - 0.5) * L * 0.96];
        if (nodes.every((n) => Math.hypot(n.p[0] - p[0], n.p[1] - p[1], n.p[2] - p[2]) > 38)) {
            nodes.push({p: p, w: 0.3 + 2.2 * Math.pow(rand(), 3), links: []});
        }
    }
    const edges = [];
    nodes.forEach((n, i) => {
        const near = nodes.map((m, j) => [j, Math.hypot(m.p[0] - n.p[0], m.p[1] - n.p[1], m.p[2] - n.p[2])])
            .filter((x) => x[0] !== i && x[1] < 115).sort((x, y) => x[1] - y[1]).slice(0, 3);
        near.forEach(([j, len]) => {
            if (n.links.indexOf(j) >= 0) return;
            n.links.push(j);
            nodes[j].links.push(i);
            edges.push({i: i, j: j, len: len, weight: len * (n.w + nodes[j].w)});
        });
    });
    const pick = (list, key) => {
        const total = list.reduce((s, x) => s + x[key], 0);
        let r = rand() * total;
        for (let k = 0; k < list.length; k++) {
            r -= list[k][key];
            if (r <= 0) return list[k];
        }
        return list[list.length - 1];
    };
    const reflect = (v) => {
        if (v > half) return 2 * half - v;
        if (v < -half) return -2 * half - v;
        return v;
    };
    const start = new Float32Array(count * 3), web = new Float32Array(count * 3), info = new Float32Array(count * 4);
    const kinds = new Uint8Array(count);
    const expo = () => -Math.log(1 - rand() * 0.999);
    for (let i = 0; i < count; i++) {
        const r = rand();
        let p, tf, ell, size, kind;
        if (r < 0.18) {
            // Clusters in the nodes: galaxies form first here, most of them become ellipticals.
            const n = pick(nodes, 'w'), s = 1.8 + 3.2 * n.w;
            p = [n.p[0] + gauss(rand) * s, n.p[1] + gauss(rand) * s, n.p[2] + gauss(rand) * s];
            tf = 0.14 + expo() * 0.55 / (0.5 + n.w);
            ell = rand() < 0.6 ? 1 : 0;
            size = 1.35;
            kind = 0;
        } else if (r < 0.7) {
            const e = pick(edges, 'weight'), a = nodes[e.i].p, b = nodes[e.j].p;
            const u0 = rand() * 2 - 1, u = 0.5 + 0.5 * Math.sign(u0) * Math.pow(Math.abs(u0), 0.7);
            const s = 1.4 + 1.2 * rand();
            p = [a[0] + (b[0] - a[0]) * u + gauss(rand) * s, a[1] + (b[1] - a[1]) * u + gauss(rand) * s,
                 a[2] + (b[2] - a[2]) * u + gauss(rand) * s];
            tf = 0.3 + expo() * 1.3;
            ell = rand() < 0.25 ? 1 : 0;
            size = 1;
            kind = 1;
        } else if (r < 0.86) {
            // Walls: thin sheets between a node and two of its neighbours.
            const n = nodes[Math.floor(rand() * nodes.length)];
            if (n.links.length < 2) { i--; continue; }
            const b = nodes[n.links[Math.floor(rand() * n.links.length)]].p;
            const c = nodes[n.links[Math.floor(rand() * n.links.length)]].p;
            let u = rand(), v = rand();
            if (u + v > 1) { u = 1 - u; v = 1 - v; }
            p = [0, 1, 2].map((k) => n.p[k] + (b[k] - n.p[k]) * u + (c[k] - n.p[k]) * v + gauss(rand) * 3.2);
            tf = 0.6 + expo() * 2.0;
            ell = rand() < 0.15 ? 1 : 0;
            size = 0.85;
            kind = 2;
        } else {
            p = [(rand() - 0.5) * L, (rand() - 0.5) * L, (rand() - 0.5) * L];
            tf = 1.0 + expo() * 3.0;
            ell = rand() < 0.1 ? 1 : 0;
            size = 0.7;
            kind = 3;
        }
        p = p.map(reflect);
        // The start: the web smeared by about 20 Mpc — the almost uniform gas after the Big Bang.
        const q = p.map((v) => reflect(v + gauss(rand) * 19));
        start.set(q, i * 3);
        web.set(p, i * 3);
        info.set([Math.min(tf, 12.5), ell, size * Math.exp(gauss(rand) * 0.4), rand()], i * 4);
        kinds[i] = kind;
    }
    return {start: start, web: web, info: info, kinds: kinds, count: count};
}

export default class BigBang {
    constructor(theatre) {
        this.th = theatre;
        this.duration = KEYS[KEYS.length - 1][0];
        this.cosmo = new Cosmology();
        this.camera = {log: this.camLog(this.cosmo.a(1 / YEAR)), min: -7.5, max: 4, dir: [0.55, 0.42, 1]};
        this.unit = MPC;
        this.bloom = 0.7;
        this.hotGain = byTier(theatre, [1, 0.82, 0.82]);
        this.near = 1e-14;
        this.target = new THREE.Vector3();
        this.corner = new THREE.Vector3();
        this.world = new THREE.Vector3();
        this.probe = new THREE.Vector3();
        this.color = new THREE.Color();
    }

    async build() {
        const th = this.th, low = th.tier === 'low' || !th.tier;
        const rand = random(1965);
        const count = byTier(th, [20000, 45000, 80000]);
        const w = makeWeb(count, rand);
        this.group = new THREE.Group();
        th.scene.add(this.group);

        // Shuffle so that the first part of the buffers is a fair sample of all places (the haze uses it).
        for (let i = count - 1; i > 0; i--) {
            const j = Math.floor(rand() * (i + 1));
            for (let k = 0; k < 3; k++) {
                let t = w.start[i * 3 + k]; w.start[i * 3 + k] = w.start[j * 3 + k]; w.start[j * 3 + k] = t;
                t = w.web[i * 3 + k]; w.web[i * 3 + k] = w.web[j * 3 + k]; w.web[j * 3 + k] = t;
            }
            for (let k = 0; k < 4; k++) {
                const t = w.info[i * 4 + k]; w.info[i * 4 + k] = w.info[j * 4 + k]; w.info[j * 4 + k] = t;
            }
            const t = w.kinds[i]; w.kinds[i] = w.kinds[j]; w.kinds[j] = t;
        }

        const u = {
            pixel: th.u.pixel, uA: {value: 1}, uClust: {value: 0}, uT: {value: 0}, uSpark: {value: 1},
            uGas: {value: new THREE.Vector3()}, uHaze: {value: new THREE.Vector3()}
        };
        this.u = u;
        const attrs = {
            position: new THREE.BufferAttribute(w.start, 3), web: new THREE.BufferAttribute(w.web, 3),
            info: new THREE.BufferAttribute(w.info, 4)
        };
        const geometry = (n) => {
            const g = new THREE.BufferGeometry();
            Object.keys(attrs).forEach((k) => g.setAttribute(k, attrs[k]));
            g.setDrawRange(0, n);
            return g;
        };
        const material = (defines, own) => new THREE.ShaderMaterial({
            vertexShader: MATTER_VERTEX, fragmentShader: MATTER_FRAGMENT, defines: defines,
            uniforms: Object.assign({}, u, own),
            transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending
        });

        // The soft glow of the gas along the web (a sample of the same particles, large and faint).
        const hazeCount = byTier(th, [2500, 5000, 9000]);
        this.hazeMat = material({HAZE: ''}, {
            maxSize: {value: 90}, uSize: {value: 16}, uGain: {value: 1}
        });
        this.haze = new THREE.Points(geometry(hazeCount), this.hazeMat);
        this.haze.frustumCulled = false;
        this.haze.renderOrder = 1;
        this.group.add(this.haze);
        // Galaxies (and the gas before them).
        this.galaxyMat = material(low ? {LOW: ''} : {}, {
            maxSize: {value: 34}, uSize: {value: 2.4}, uGain: {value: byTier(th, [0.3, 0.11, 0.065])}
        });
        this.galaxies = new THREE.Points(geometry(count), this.galaxyMat);
        this.galaxies.frustumCulled = false;
        this.galaxies.renderOrder = 3;
        this.group.add(this.galaxies);
        this.hazeGain = byTier(th, [0.45, 0.16, 0.09]);

        // Ionised bubbles around the earliest galaxies of the nodes and filaments.
        {
            const want = byTier(th, [220, 420, 700]), idx = [];
            for (let i = 0; i < count && idx.length < want; i++) {
                if (w.info[i * 4] < 0.62 && w.kinds[i] < 2) idx.push(i);
            }
            const n = idx.length, s = new Float32Array(n * 3), p = new Float32Array(n * 3), f = new Float32Array(n * 4);
            idx.forEach((i, k) => {
                s.set(w.start.subarray(i * 3, i * 3 + 3), k * 3);
                p.set(w.web.subarray(i * 3, i * 3 + 3), k * 3);
                f.set([w.info[i * 4], 14 + 16 * rand(), 0, rand()], k * 4);
            });
            const g = new THREE.BufferGeometry();
            g.setAttribute('position', new THREE.BufferAttribute(s, 3));
            g.setAttribute('web', new THREE.BufferAttribute(p, 3));
            g.setAttribute('info', new THREE.BufferAttribute(f, 4));
            this.bubbleMat = new THREE.ShaderMaterial({
                vertexShader: BUBBLE_VERTEX, fragmentShader: BUBBLE_FRAGMENT,
                uniforms: {
                    pixel: th.u.pixel, maxSize: {value: 220}, uA: u.uA, uClust: u.uClust, uT: u.uT,
                    uFade: {value: 0}, uColor: {value: new THREE.Color(0.08, 0.1, 0.3).multiplyScalar(byTier(th,
                                                                                                       [1.3, 1, 0.8]))}
                },
                transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending
            });
            this.bubbles = new THREE.Points(g, this.bubbleMat);
            this.bubbles.frustumCulled = false;
            this.bubbles.renderOrder = 2;
            this.group.add(this.bubbles);
        }

        // The comoving cube: its edges grow with a(t).
        {
            const h = L / 2, c = [];
            const v = [[-h, -h, -h], [h, -h, -h], [h, h, -h], [-h, h, -h],
                       [-h, -h, h], [h, -h, h], [h, h, h], [-h, h, h]];
            [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]]
                .forEach(([a, b]) => c.push(...v[a], ...v[b]));
            const g = new THREE.BufferGeometry();
            g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(c), 3));
            this.boxMat = new THREE.ShaderMaterial({
                vertexShader: LINES.vertex, fragmentShader: LINES.fragment,
                uniforms: {fade: {value: 1}, color: {value: new THREE.Color(0.45, 0.6, 0.9)}, opacity: {value: 0.3}},
                transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending
            });
            this.box = new THREE.LineSegments(g, this.boxMat);
            this.box.frustumCulled = false;
            this.box.renderOrder = 4;
            this.group.add(this.box);
        }

        // The sky: plasma glow, then the relic radiation.
        this.cmb = th.texture('cmb', '#7a6a5a');
        this.skyMat = new THREE.ShaderMaterial({
            vertexShader: SKY_VERTEX, fragmentShader: SKY_FRAGMENT,
            uniforms: {
                map: {value: this.cmb}, hasMap: {value: 0}, uColor: {value: new THREE.Color()}, uBright: {value: 1},
                uFog: {value: 1}, uFlow: {value: 0}, uPlanck: {value: 0}, uAmp: {value: 0.5},
                uEdge: {value: new THREE.Color()},
                uTexel: {value: new THREE.Vector2(1 / 1024, 1 / 512)}
            },
            side: THREE.BackSide, depthWrite: false, depthTest: false
        });
        this.sky = new THREE.Mesh(new THREE.SphereGeometry(1, 64, 32), this.skyMat);
        this.sky.frustumCulled = false;
        this.sky.renderOrder = -10;
        this.group.add(this.sky);
    }

    /** Camera distance (log10 of Mpc) for the scale factor: it backs away slower than the cube grows. */
    camLog(a) {
        const la = Math.log10(a), lr = Math.log10(9.3e-4), lg = Math.log10(0.04);
        let app;
        if (la <= lr) app = 0.52;
        else if (la <= lg) app = 0.52 + 0.16 * (la - lr) / (lg - lr);
        else app = 0.68 + 0.32 * (la - lg) / -lg;
        return Math.log10(a * L * 2.5 / app);
    }

    update(p) {
        const lt = logAgeAt(p), years = Math.pow(10, lt), a = this.cosmo.a(years), T = T_CMB / a, tg = years / 1e9;
        this.a = a;
        const u = this.u;
        u.uA.value = a;
        const D = a > 1e-4 ? this.cosmo.growth(a) : 0;
        u.uClust.value = Math.min(1, Math.pow(Math.max(D, 0), 0.7));
        u.uT.value = tg;
        this.group.rotation.y = 0.3 - 0.008 * p;
        this.group.updateMatrixWorld();

        // Transparency at 380 000 years: the fog lifts, the light runs free and cools.
        const clear = smooth(LOG_REC - 0.12, LOG_REC + 0.06, lt);
        const sky = this.skyMat.uniforms;
        sky.hasMap.value = this.cmb.userData.loaded ? 1 : 0;
        // Colours are drawn as a black body of 0.7·T, a little warmer than true, so that the cooling reads on a
        // screen; above some 6500 K the true glow is bluish-white, shown here as white-hot.
        blackbody(Math.min(T * 0.7, 4600), sky.uColor.value);
        blackbody(Math.min(T * 0.5, 2700), sky.uEdge.value);
        const hot = (0.82 + 0.12 * smooth(4, -7.5, lt)) * this.hotGain;
        const glow = Math.pow(smooth(520, 2950, T), 1.6);
        sky.uBright.value = clear < 1 ? hot * (1 - clear) + glow * 1.15 * clear : glow * 1.15;
        sky.uFog.value = 1 - clear;
        sky.uAmp.value = 0.55 - 0.2 * clear;
        // A soft bloom in the glowing fog, a stronger one for the stars.
        this.bloom = 0.3 + 0.45 * smooth(7.5, 8.3, lt);
        sky.uFlow.value = -0.35 * lt;
        // Today the relic radiation is microwaves of 2.7 K: shown in Planck's false colours.
        sky.uPlanck.value = 0.025 * smooth(59.5, 63.5, p);
        const d = Math.pow(10, this.th.engine.logD);
        this.sky.scale.setScalar(d * 300);

        // Gas: glowing like the radiation just after it is set free, then dark and slowly gathering.
        const gasGlow = 0.5 * glow * clear, dark = 0.075 * smooth(5.9, 6.8, lt) * (1 - 0.7 * smooth(8.9, 9.7, lt));
        const c = sky.uColor.value;
        u.uGas.value.set(c.r * gasGlow + 0.55 * dark, c.g * gasGlow + 0.6 * dark, c.b * gasGlow + 1.0 * dark);
        const hz = this.hazeGain * clear;
        const hazeDark = 0.018 * smooth(6.2, 7.6, lt), hazeLit = 0.022 * smooth(8.2, 9.3, lt);
        u.uHaze.value.set(hz * (c.r * gasGlow * 0.08 + 0.5 * hazeDark + 0.8 * hazeLit),
                          hz * (c.g * gasGlow * 0.08 + 0.55 * hazeDark + 0.72 * hazeLit),
                          hz * (c.b * gasGlow * 0.08 + 1.0 * hazeDark + 0.85 * hazeLit));
        this.galaxies.visible = clear > 0;
        this.haze.visible = clear > 0;
        this.bubbleMat.uniforms.uFade.value = smooth(0.12, 0.25, tg) * (1 - smooth(0.8, 1.15, tg));
        this.bubbles.visible = tg > 0.1 && tg < 1.2;

        this.box.scale.setScalar(a);
        // Dark edges over the bright plasma, faint light ones over the dark.
        const over = clear < 0.5;
        this.boxMat.blending = over ? THREE.NormalBlending : THREE.AdditiveBlending;
        this.boxMat.uniforms.color.value.setRGB(over ? 0.12 : 0.45, over ? 0.07 : 0.6, over ? 0.03 : 0.9);
        this.boxMat.uniforms.opacity.value = over ? 0.85 : 0.32 - 0.12 * smooth(9.2, 10, lt);
        return this.target;
    }

    autoLog(p) {
        return this.camLog(this.cosmo.a(Math.pow(10, logAgeAt(p))));
    }

    /** The age in the unit that fits: seconds and minutes at first, then years. */
    age(years) {
        const th = this.th;
        if (years < 2) return th.span(years * YEAR);
        if (years < 1e4) {
            const n = Math.round(years);
            return th.num(n) + '\u00a0' + (th.lang === 'ky' ? 'жыл' : window.Cosmos.core.plural(n, th.s.scen.years));
        }
        if (years >= 1e9) return th.num(years / 1e9, 1) + '\u00a0' + th.s.when.gyr;
        return th.years(years);
    }

    clock(p) {
        return (this.th.lang === 'ky' ? 'Курагы: ' : 'Возраст: ') + this.age(Math.pow(10, logAgeAt(p)));
    }

    rate(speed, p) {
        const r = rateAt(p);
        if (r <= 0) return this.th.lang === 'ky' ? 'бүгүн' : 'сегодня';
        return this.th.perSecond(this.age(r * speed));
    }

    stage(p) { return stageAt(STARTS, p); }

    labels() {
        if (!this.group) return [];
        // The side of the cube at the corner that stands highest and leftmost on the screen (room for the text).
        const a = this.a || 1, cam = this.th.engine.camera, h = L / 2 * a;
        let best = -Infinity;
        for (let i = 0; i < 8; i++) {
            this.probe.set(i & 1 ? h : -h, i & 2 ? h : -h, i & 4 ? h : -h);
            this.group.localToWorld(this.probe);
            this.world.copy(this.probe);
            this.probe.project(cam);
            const score = this.probe.y - this.probe.x;
            if (score > best) {
                best = score;
                this.corner.copy(this.world);
            }
        }
        const text = window.Cosmos.core.distance(a * L * MPC, this.th.s.units);
        return [{pos: this.corner, text: 'Куб: ' + text}];
    }
}
