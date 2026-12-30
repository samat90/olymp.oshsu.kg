/* «Код Вселенной», scenario: a star torn apart by a black hole (a tidal disruption event). Units: the Schwarzschild
 * radius of the hole, rs = 2GM/c² ≈ 2,95 million km for 10⁶ solar masses; time in seconds after the pericentre.
 *
 * A star like the Sun (radius 0.236 rs) falls on a parabolic orbit; its pericentre (21 rs) lies inside the tidal
 * radius r_t = R* (M_bh / M*)^1/3 ≈ 23.6 rs, where the difference of the hole's pull across the star beats the star's
 * own gravity. Until it crosses r_t the star keeps together (stretched a little by the tide, ∝ r⁻³); there its gas is
 * set free and every parcel flies on its own Kepler orbit from the position it had in the star (the frozen-in
 * approximation): the parcels on the near side are bound (specific energy ≈ −GM · R* / r_t²) and come back after
 * 1–2 months, the far half leaves on hyperbolae at thousands of km/s. Every orbit is solved analytically (Kepler's
 * equation), so the picture at any moment does not depend on how the pupil got there.
 * Coming back to the pericentre the bound gas meets itself: its orbits are circularised (the angular momentum kept,
 * the eccentricity damped over ~12 days, the pericentre turning by the relativistic 3π rs / p per orbit) into a hot
 * disc at ~2 r_p; the fall-back rate ∝ t^−5/3 drives the flare that telescopes see for months.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {glow} from '../level.js';
import {keyed, stageAt, byTier, smooth, random} from '../theatre.js';
import {blackHole} from './blackhole.js';

const RS = 2.9532e9;                       // m, Schwarzschild radius of 10⁶ solar masses
const MU = 1.32712e26 / (RS * RS * RS);    // GM in rs³/s²
const RSTAR = 6.957e8 / RS;                // the Sun's radius, rs
const RT = RSTAR * 100;                    // tidal radius: R* (10⁶)^1/3
const RP = 21;                             // pericentre, rs
const KP = Math.sqrt(2 * RP * RP * RP / MU);
const OMEGA = 0.5;                         // direction of the pericentre in the plane y = 0
const HOUR = 3600, DAY = 86400;
const TAU_C = 12 * DAY;                    // circularisation of the returning gas
const TAU_S = 40 * DAY;                    // spreading of the disc
const UNBOUND = 1e12;

// Playback seconds → seconds after the pericentre: the fall, the passage and the months of the flare.
const TIMELINE = [[0, -10 * HOUR], [9, -1.6 * HOUR], [14, -0.3 * HOUR], [24, 1.5 * HOUR], [30, 12 * HOUR],
                  [38, 5 * DAY], [46, 45 * DAY], [56, 120 * DAY], [65, 365 * DAY]];
const STARTS = [-1e12, -2.2 * HOUR, -0.35 * HOUR, 0.4 * HOUR, 14 * HOUR, 33 * DAY, 52 * DAY, 110 * DAY];

export const stages = [
    {ru: 'Звезда вроде Солнца падает на чёрную дыру в миллион масс Солнца. Радиус горизонта дыры — 3 млн км, ' +
         'вчетверо больше радиуса звезды.',
     ky: 'Күнгө окшош жылдыз Күндүн миллион массасындай кара тешикке кулап баратат. Тешиктин горизонтунун радиусу ' +
         '— 3 млн км, жылдыздын радиусунан төрт эсе чоң.'},
    {ru: 'Приливные силы: ближнюю к дыре сторону звезды тянет сильнее, чем дальнюю. Звезда вытягивается вдоль ' +
         'линии на дыру.',
     ky: 'Ташкын күчтөрү: жылдыздын тешикке жакын жагы алыскы жагына караганда күчтүүрөөк тартылат. Жылдыз тешикти ' +
         'көздөй созулат.'},
    {ru: 'Звезда пересекла приливный радиус — 70 млн км от дыры. Притяжение дыры сильнее собственной гравитации ' +
         'звезды: её разрывает.',
     ky: 'Жылдыз ташкын радиусун кесип өттү — тешиктен 70 млн км. Тешиктин тартылуусу жылдыздын өз тартылуусунан ' +
         'күчтүү: аны айрып салат.'},
    {ru: 'Спагеттификация: звезда растянута в длинную тонкую струю газа. У дыры газ несётся со скоростью 65 тыс. ' +
         'км/с.',
     ky: 'Спагеттификация: жылдыз узун ичке газ агымына созулду. Тешиктин жанында газ 65 миң км/с ылдамдыкта учат.'},
    {ru: 'Половина газа связана с дырой и вернётся к ней. Другая половина улетает навсегда со скоростью тысяч ' +
         'км/с.',
     ky: 'Газдын жарымы тешикке байланган жана ага кайтып келет. Калган жарымы секундасына миңдеген км ылдамдык ' +
         'менен биротоло учуп кетет.'},
    {ru: 'Через месяц газ возвращается, сталкивается сам с собой и собирается в диск, раскалённый до сотен тысяч ' +
         'градусов.',
     ky: 'Бир айдан кийин газ кайтып келип, өзү менен өзү кагылышып, жүздөгөн миң градуска чейин ысыган дискке ' +
         'чогулат.'},
    {ru: 'Вспышка: диск светит в рентгене и ультрафиолете как десятки миллиардов Солнц. Такие вспышки видят ' +
         'телескопы: ASASSN-14li, AT2019dsg.',
     ky: 'Жарылуу: диск рентген жана ультракызгылт көк нурларда ондогон миллиард Күндөй жарык чачат. Мындай ' +
         'жарылууларды телескоптор көрөт: ASASSN-14li, AT2019dsg.'},
    {ru: 'Вспышка гаснет месяцами: газа падает всё меньше, примерно как t в степени −5/3. Остаток звезды уходит в ' +
         'межзвёздное пространство.',
     ky: 'Жарылуу айлап өчөт: кулаган газ барган сайын азаят, болжол менен t нын −5/3 даражасындай. Жылдыздын ' +
         'калдыгы жылдыздар аралык мейкиндикке кетет.'}
];

export const note = {
    ru: 'Модель: газ звезды летит по орбитам Кеплера, образование диска упрощено. Масштабы и время настоящие.',
    ky: 'Модель: жылдыздын газы Кеплер орбиталары боюнча учат, дисктин пайда болушу жөнөкөйлөтүлгөн. Өлчөмдөр жана ' +
        'убакыт чыныгы.'
};

function timeAt(p) {
    for (let i = 1; i < TIMELINE.length; i++) {
        const a = TIMELINE[i - 1], b = TIMELINE[i];
        if (p <= b[0]) return a[1] + (b[1] - a[1]) * (p - a[0]) / (b[0] - a[0]);
    }
    return TIMELINE[TIMELINE.length - 1][1];
}

function rateAt(p) {
    for (let i = 1; i < TIMELINE.length; i++) {
        const a = TIMELINE[i - 1], b = TIMELINE[i];
        if (p < b[0]) return (b[1] - a[1]) / (b[0] - a[0]);
    }
    return 0;
}

/** The star's centre on its parabola (Barker's equation): position and velocity in rs and rs/s. */
export function starAt(t, pos, vel) {
    const W = 1.5 * Math.abs(t) / KP;
    const B = Math.cbrt(W + Math.sqrt(W * W + 1));
    const D = Math.sign(t) * (B - 1 / B);
    const X = RP * (1 - D * D), Y = 2 * RP * D;
    const dD = 1 / (KP * (1 + D * D));
    const c = Math.cos(OMEGA), s = Math.sin(OMEGA);
    if (pos) pos.set(X * c - Y * s, 0, X * s + Y * c);
    if (vel) {
        const VX = -2 * RP * D * dD, VY = 2 * RP * dD;
        vel.set(VX * c - VY * s, 0, VX * s + VY * c);
    }
    return RP * (1 + D * D);
}

/** The time when the star crosses the tidal radius on its way in. */
const T_FREE = (() => {
    const cosNu = 2 * RP / RT - 1;
    const D = -Math.sqrt((1 - cosNu) / (1 + cosNu));
    return KP * (D + D * D * D / 3);
})();

/** E − e·sinE = M (elliptic) for e up to ~0.99; a cubic start where M is small and the orbit nearly parabolic. */
function keplerE(M, e, guess) {
    let E;
    if (guess !== undefined) E = guess;
    else if (Math.abs(M) < 1) {
        const p = 6 * (1 - e) / e, q = 6 * M / e;
        const d = Math.sqrt(q * q / 4 + p * p * p / 27);
        E = Math.max(-Math.PI, Math.min(Math.PI, Math.cbrt(q / 2 + d) + Math.cbrt(q / 2 - d)));
    } else E = M + 0.85 * e * Math.sign(Math.sin(M));
    for (let k = 0; k < 30; k++) {
        const dE = (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
        E -= Math.max(-1, Math.min(1, dE));
        if (Math.abs(dE) < 1e-11) break;
    }
    return E;
}

/** e·sinhH − H = M (hyperbolic). */
function keplerH(M, e, guess) {
    let H;
    if (guess !== undefined) H = guess;
    else if (Math.abs(M) < 3) {
        const p = 6 * (e - 1) / e, q = 6 * M / e;
        const d = Math.sqrt(q * q / 4 + p * p * p / 27);
        H = Math.cbrt(q / 2 + d) + Math.cbrt(q / 2 - d);
    } else H = Math.sign(M) * Math.log(2 * Math.abs(M) / e + 1.8);
    for (let k = 0; k < 40; k++) {
        const dH = (e * Math.sinh(H) - H - M) / (e * Math.cosh(H) - 1);
        H -= Math.max(-1, Math.min(1, dH));
        if (Math.abs(dH) < 1e-11) break;
    }
    return H;
}

function wrap(M) {
    return M - 2 * Math.PI * Math.floor((M + Math.PI) / (2 * Math.PI));
}

/**
 * The debris: every parcel's conic from its position in the star when it was set free. Elements per parcel (float64):
 * e, a, n, time of pericentre, the unit vectors P (to the pericentre) and Q, p = a|1 − e²|, return time.
 */
export function makeDebris(count, seed) {
    const rand = random(seed);
    const el = new Float64Array(count * 12);
    const offset = new Float64Array(count * 3);
    const c = new THREE.Vector3(), v = new THREE.Vector3();
    starAt(T_FREE, c, v);
    const r = new THREE.Vector3(), h = new THREE.Vector3(), ev = new THREE.Vector3(), Q = new THREE.Vector3();
    for (let i = 0; i < count; i++) {
        // A centrally condensed star: more gas near the middle.
        let x, y, z, d2;
        do {
            x = 2 * rand() - 1; y = 2 * rand() - 1; z = 2 * rand() - 1;
            d2 = x * x + y * y + z * z;
        } while (d2 > 1 || d2 < 1e-6);
        const k = RSTAR * Math.pow(Math.sqrt(d2), 0.6) / Math.sqrt(d2);
        x *= k; y *= k; z *= k;
        offset.set([x, y, z], i * 3);
        r.set(c.x + x, c.y + y, c.z + z);
        h.crossVectors(r, v);
        const rl = r.length();
        ev.crossVectors(v, h).multiplyScalar(1 / MU).addScaledVector(r, -1 / rl);
        const e = ev.length();
        const pl = h.lengthSq() / MU;
        const P = ev.clone().multiplyScalar(1 / e);
        Q.crossVectors(h, P).normalize();
        const nu = Math.atan2(r.dot(Q), r.dot(P));
        let a, n, tp, tr;
        if (e < 1) {
            a = pl / (1 - e * e);
            n = Math.sqrt(MU / (a * a * a));
            const E = 2 * Math.atan(Math.sqrt((1 - e) / (1 + e)) * Math.tan(nu / 2));
            tp = T_FREE - (E - e * Math.sin(E)) / n;
            tr = tp + 2 * Math.PI / n;
        } else {
            a = pl / (e * e - 1);
            n = Math.sqrt(MU / (a * a * a));
            const H = 2 * Math.atanh(Math.sqrt((e - 1) / (e + 1)) * Math.tan(nu / 2));
            tp = T_FREE - (e * Math.sinh(H) - H) / n;
            tr = UNBOUND;
        }
        el.set([e, a, n, tp, P.x, P.y, P.z, Q.x, Q.y, Q.z, pl, tr], i * 12);
    }
    return {el, offset, count};
}

/** 0 behind the shadow of the hole (seen from the camera), 1 elsewhere; nothing is lensed. */
const HIDE = /* glsl */`
float cz_shown(vec3 w) {
    vec3 toP = w - cameraPosition;
    float dB = max(length(cameraPosition), 1e-3);
    vec3 nb = -cameraPosition / dB;
    float along = dot(toP, nb);
    if (along <= dB) return 1.0;
    float ang = length(toP - along * nb) / along;
    float th = 2.598 / dB;
    return smoothstep(th * 0.9, th * 1.08, ang);
}
`;

const POINT_VERTEX = /* glsl */`
attribute float size;
attribute float tret;
attribute float seed;
uniform float pixel;
uniform float maxSize;
uniform float gain;
uniform float time;
uniform float grow;
uniform float appear;
uniform float flare;
uniform float cool;
uniform float hotGain;
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
${HIDE}
void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    float d = max(-mv.z, 1e-6);
    // Gas back at the hole and circularised: hot, blue-white; the stream: the star's light, cooling to orange.
    float heat = clamp((time - tret) / ${(8 * DAY).toFixed(1)}, 0.0, 1.0);
    // The stream is narrow where it passes the hole and wide far out; the disc gas is a soft haze.
    float s = size * mix(min(grow, 0.03 * length(position) + 0.02), 0.7 + 0.8 * seed, heat);
#ifdef HAZE
    // A wide faint glow over the same gas.
    s *= 5.0;
#endif
    float px = s * pixel / d;
    float shown = clamp(px, 1.0, maxSize);
    vAlpha = gain * mix(1.0, hotGain, heat) * appear * clamp(px / shown, 0.0, 1.0);
    vAlpha *= px > maxSize ? maxSize / px : 1.0;
#ifdef HAZE
    vAlpha *= 0.07;
#endif
    vec3 stream = mix(vec3(1.0, 0.86, 0.66), vec3(1.0, 0.42, 0.16), cool) * (1.0 - 0.35 * cool);
    vec3 hot = mix(vec3(0.62, 0.76, 1.0), vec3(1.0, 0.95, 0.9), seed) * (0.35 + 1.2 * flare);
    vColor = mix(stream, hot, heat);
    vAlpha *= cz_shown((modelMatrix * vec4(position, 1.0)).xyz);
    gl_PointSize = shown;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const POINT_FRAGMENT = /* glsl */`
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
    float g = exp(-r2 * 4.0) + 0.1 * exp(-r2 * 1.3);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

/** A line in the scene hidden behind the shadow of the hole (the tidal radius). */
const RING = {
    vertex: /* glsl */`
varying float vShow;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
${HIDE}
void main() {
    vec3 w = (modelMatrix * vec4(position, 1.0)).xyz;
    vShow = cz_shown(w);
    gl_Position = projectionMatrix * viewMatrix * vec4(w, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying float vShow;
uniform vec3 color;
uniform float fade;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    gl_FragColor = vec4(color * 0.55 * fade * vShow, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The star: boiling surface, darker limb, stretched by the tide along the line to the hole. */
const STAR = {
    vertex: /* glsl */`
uniform mat3 deform;
uniform mat3 deformN;
uniform vec3 centre;
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vLocal = normalize(position);
    vec3 w = centre + deform * position;
    vWorld = w;
    vec4 mv = viewMatrix * vec4(w, 1.0);
    vPos = mv.xyz;
    vNormal = normalize(mat3(viewMatrix) * normalize(deformN * normal));
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
varying vec3 vWorld;
uniform float time;
uniform float fade;
uniform float strain;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${HIDE}
void main() {
    #include <logdepthbuf_fragment>
    if (cz_shown(vWorld) < 0.5) discard;
    float mu = max(dot(normalize(vNormal), normalize(-vPos)), 0.0);
    float limb = 1.0 - 0.6 * (1.0 - mu) - 0.2 * (1.0 - mu * mu);
    float g = cz_fbm(vLocal * 16.0 + vec3(time * 0.01, time * 0.008, -time * 0.006));
    float cells = 0.8 + 0.45 * g;
    // The tide heats and churns the surface as the star is pulled apart.
    float churn = cz_fbm(vLocal * 3.0 - vec3(0.0, time * 0.0015, 0.0));
    cells *= 1.0 + strain * 0.7 * churn;
    vec3 color = mix(vec3(0.95, 0.4, 0.1), vec3(1.0, 0.82, 0.58), limb) * cells;
    gl_FragColor = vec4(color * limb * 1.3 * fade, fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

export default class TidalDisruption {
    constructor(theatre) {
        this.th = theatre;
        this.duration = TIMELINE[TIMELINE.length - 1][0];
        this.camera = {log: 0.4, min: -0.3, max: 3.6, dir: [0.3, 0.3, 0.9]};
        this.bloom = 0.9;
        this.unit = RS;
        this.near = 1e-4;
        this.c = new THREE.Vector3();
        this.v = new THREE.Vector3();
        this.dir = new THREE.Vector3();
        this.target = new THREE.Vector3();
        this.wrote = null;
    }

    async build() {
        const th = this.th;
        this.hole = blackHole(th, {tPeak: 30000, discPow: 1.7, discOut: 48, skyGain: 0.42});
        this.hole.u.discGain.value = 0;
        th.scene.add(this.hole.mesh);

        const N = byTier(th, [6000, 15000, 30000]);
        this.debris = makeDebris(N, 7);
        this.N = N;
        this.guess = new Float64Array(N);
        this.mguess = new Float64Array(N).fill(1e9);
        const rand = random(11);
        const pos = new Float32Array(N * 3), size = new Float32Array(N), tret = new Float32Array(N);
        const seed = new Float32Array(N);
        this.extra = new Float32Array(N * 3);   // spread of the disc, height, phase
        let tmin = Infinity;
        for (let i = 0; i < N; i++) {
            const e = this.debris.el, k = i * 12;
            size[i] = 0.6 + 0.8 * rand();
            seed[i] = rand();
            const tr = e[k + 11];
            tret[i] = tr === UNBOUND ? 1e12 : tr;
            if (tr < tmin) tmin = tr;
            this.extra.set([-0.35 + 1.05 * rand(), (rand() - 0.5) * 0.08, rand() * Math.PI * 2], i * 3);
        }
        // The first gas back: the beginning of the flare; its peak about half as late again.
        this.tmin = tmin;
        this.tpeak = tmin * 1.5;
        const g = new THREE.BufferGeometry();
        const attr = new THREE.BufferAttribute(pos, 3);
        attr.setUsage(THREE.DynamicDrawUsage);
        g.setAttribute('position', attr);
        g.setAttribute('size', new THREE.BufferAttribute(size, 1));
        g.setAttribute('tret', new THREE.BufferAttribute(tret, 1));
        g.setAttribute('seed', new THREE.BufferAttribute(seed, 1));
        this.pu = {
            pixel: th.u.pixel, maxSize: {value: 32}, gain: {value: 1}, time: {value: 0},
            grow: {value: 0.05}, appear: {value: 0}, flare: {value: 0}, cool: {value: 0}, hotGain: {value: 0.3}
        };
        const pm = new THREE.ShaderMaterial({
            vertexShader: POINT_VERTEX, fragmentShader: POINT_FRAGMENT, uniforms: this.pu,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        });
        this.points = new THREE.Points(g, pm);
        this.points.frustumCulled = false;
        this.points.renderOrder = 2;
        th.scene.add(this.points);
        const hm = pm.clone();
        hm.uniforms = Object.assign({}, this.pu, {maxSize: {value: 96}});
        hm.defines = {HAZE: 1};
        this.haze = new THREE.Points(g, hm);
        this.haze.frustumCulled = false;
        this.haze.renderOrder = 1;
        th.scene.add(this.haze);
        this.pos = pos;
        this.gain = 6000 / N;

        // The star itself until it comes apart.
        this.su = {
            deform: {value: new THREE.Matrix3()}, deformN: {value: new THREE.Matrix3()},
            centre: {value: new THREE.Vector3()},
            time: th.u.time, fade: {value: 1}, strain: {value: 0}
        };
        this.star = new THREE.Mesh(new THREE.SphereGeometry(1, 64, 40), new THREE.ShaderMaterial({
            vertexShader: STAR.vertex, fragmentShader: STAR.fragment, uniforms: this.su, transparent: true
        }));
        this.star.frustumCulled = false;
        this.star.renderOrder = 1;
        th.scene.add(this.star);
        this.starFade = {value: 1};
        this.starGlow = glow(this.starFade, '#ffd9a0', 0.55, 3.0);
        this.starGlow.renderOrder = 3;
        th.scene.add(this.starGlow);


        // The tidal radius as a faint circle in the plane of the orbit.
        this.ringFade = {value: 0};
        const pts = [];
        for (let i = 0; i < 180; i++) {
            const a = i / 180 * Math.PI * 2;
            pts.push(new THREE.Vector3(Math.cos(a) * RT, 0, Math.sin(a) * RT));
        }
        this.ring = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), new THREE.ShaderMaterial({
            vertexShader: RING.vertex, fragmentShader: RING.fragment,
            uniforms: {fade: this.ringFade, color: {value: new THREE.Color('#ff9a6a')}},
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.ring.frustumCulled = false;
        th.scene.add(this.ring);
        // The star's parabola, faint, while it matters.
        this.pathFade = {value: 0};
        const path = [];
        for (let i = -165; i <= 165; i += 1.5) {
            const nu = (i * Math.PI / 180), rr = 2 * RP / (1 + Math.cos(nu)), a = nu + OMEGA;
            path.push(new THREE.Vector3(rr * Math.cos(a), 0, rr * Math.sin(a)));
        }
        this.path = new THREE.Line(new THREE.BufferGeometry().setFromPoints(path), new THREE.ShaderMaterial({
            vertexShader: RING.vertex, fragmentShader: RING.fragment,
            uniforms: {fade: this.pathFade, color: {value: new THREE.Color('#8fb4ff')}},
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.path.frustumCulled = false;
        th.scene.add(this.path);
        this.ringAt = new THREE.Vector3(Math.cos(OMEGA - 1.2) * RT, 0, Math.sin(OMEGA - 1.2) * RT);
        this.tmp = new THREE.Vector3();
        this.holeAt = new THREE.Vector3(0, 3, 0);
    }

    /** Light of the flare (peak = 1): the gas starts to come back at tmin, the rate falls as t^−5/3 after the peak. */
    luminosity(t) {
        if (t <= this.tmin) return 0;
        if (t < this.tpeak) return smooth(this.tmin, this.tpeak, t);
        return Math.pow(t / this.tpeak, -5 / 3);
    }

    /** Every parcel at time t. */
    place(t, jumped) {
        const el = this.debris.el, off = this.debris.offset, out = this.pos, ex = this.extra;
        const N = this.N, c = this.c;
        if (t <= T_FREE) {
            starAt(t, c);
            for (let i = 0, j = 0; i < N; i++, j += 3) {
                out[j] = c.x + off[j];
                out[j + 1] = c.y + off[j + 1];
                out[j + 2] = c.z + off[j + 2];
            }
            return;
        }
        for (let i = 0, j = 0, k = 0; i < N; i++, j += 3, k += 12) {
            const e = el[k], tr = el[k + 11];
            let X, Y, Px = el[k + 4], Py = el[k + 5], Pz = el[k + 6], Qx = el[k + 7], Qy = el[k + 8], Qz = el[k + 9];
            let lift = 0;
            if (t < tr) {
                const n = el[k + 2], a = el[k + 1];
                let M = n * (t - el[k + 3]);
                if (e < 1) {
                    M = wrap(M);
                    const g = !jumped && Math.abs(M - this.mguess[i]) < 0.5 ? this.guess[i] : undefined;
                    const E = keplerE(M, e, g);
                    this.guess[i] = E;
                    X = a * (Math.cos(E) - e);
                    Y = a * Math.sqrt(1 - e * e) * Math.sin(E);
                } else {
                    const g = !jumped && Math.abs(M - this.mguess[i]) < 0.5 ? this.guess[i] : undefined;
                    const H = keplerH(M, e, g);
                    this.guess[i] = H;
                    X = a * (e - Math.cosh(H));
                    Y = a * Math.sqrt(e * e - 1) * Math.sinh(H);
                }
                this.mguess[i] = M;
            } else {
                // Back at the pericentre: the same orbit, its eccentricity damped at the same angular momentum.
                const d = t - tr, pl = el[k + 10];
                const s0 = Math.pow(1 - e * e, 1.5), fall = Math.exp(-d / TAU_C);
                const S = 1 - (1 - s0) * fall;
                const et = Math.sqrt(Math.max(0, 1 - Math.pow(S, 2 / 3)));
                const np = Math.sqrt(MU / (pl * pl * pl));
                const Mabs = np * (d - (1 - s0) * TAU_C * (1 - fall));
                const M = wrap(Mabs);
                const g = !jumped && Math.abs(M - this.mguess[i]) < 0.5 ? this.guess[i] : undefined;
                const E = keplerE(M, et, g);
                this.guess[i] = E;
                this.mguess[i] = M;
                // The disc spreads (mostly inwards, the gas is accreted) and thickens.
                const spread = 1 - ex[j] * (1 - Math.exp(-d / TAU_S));
                const at = pl * spread / (1 - et * et);
                X = at * (Math.cos(E) - et);
                Y = at * Math.sqrt(1 - et * et) * Math.sin(E);
                // The pericentre turns by 3π rs / p each orbit.
                const w = 1.5 * Mabs / pl, cw = Math.cos(w), sw = Math.sin(w);
                const px = cw * Px + sw * Qx, py = cw * Py + sw * Qy, pz = cw * Pz + sw * Qz;
                Qx = cw * Qx - sw * Px; Qy = cw * Qy - sw * Py; Qz = cw * Qz - sw * Pz;
                Px = px; Py = py; Pz = pz;
                lift = ex[j + 1] * pl * (1 - fall) * Math.sin(Mabs + ex[j + 2]);
            }
            out[j] = X * Px + Y * Qx;
            out[j + 1] = X * Py + Y * Qy + lift;
            out[j + 2] = X * Pz + Y * Qz;
        }
    }

    update(p, dt, jumped) {
        const t = timeAt(p), th = this.th, e = th.engine;
        this.t = t;
        this.place(t, jumped);
        this.points.geometry.attributes.position.needsUpdate = true;
        const box = this.bounds();
        const r = starAt(t, this.c, this.v);

        // The star: a tidal bulge ∝ r⁻³ on the way in; past the tidal radius it is torn into the stream.
        const since = t - T_FREE;
        const k = since < 0 ? 1 + 0.45 * Math.pow(RT / r, 3) : 1.45 + Math.pow(since / 900, 2) * 3;
        const fade = 1 - smooth(-120, 1100, since);
        this.su.fade.value = fade;
        this.su.strain.value = smooth(-3 * HOUR, 0, since);
        this.star.visible = fade > 0.002;
        this.su.centre.value.copy(this.c);
        const ax = this.tmp.copy(this.c).normalize();
        // deform = R* (I/√k + (k − 1/√k) a aᵀ): stretched along the line to the hole, the volume kept.
        const q = 1 / Math.sqrt(k), m = this.su.deform.value.elements, n = this.su.deformN.value.elements;
        const a = [ax.x, ax.y, ax.z];
        for (let i = 0; i < 3; i++) {
            for (let j = 0; j < 3; j++) {
                const id = i === j ? 1 : 0;
                m[j * 3 + i] = RSTAR * (id * q + (k - q) * a[i] * a[j]);
                n[j * 3 + i] = id / q + (1 / k - 1 / q) * a[i] * a[j];
            }
        }
        const cam = e.camera;
        this.starGlow.position.copy(this.c);
        const dStar = cam.position.distanceTo(this.c);
        this.starGlow.scale.setScalar(Math.max(RSTAR * 2.6, dStar * 0.012));
        this.starFade.value = fade * (0.5 + 0.5 * smooth(2, 30, dStar / RSTAR));

        // The debris appears as the star comes apart, grows wider and cools as it spreads.
        this.pu.time.value = t;
        this.pu.appear.value = smooth(-200, 700, since);
        this.pu.grow.value = keyed([[0, 0.025], [HOUR, 0.05], [8 * HOUR, 0.6], [3 * DAY, 4], [30 * DAY, 16],
                                    [365 * DAY, 40]], since);
        // Thousands of particles overlap in a thin stream: the light of one is set so the stream shines evenly.
        const overlap = this.N * this.pu.grow.value / Math.max(box.length, 0.3);
        this.pu.gain.value = Math.max(0.002, Math.min(0.4, 3.5 / overlap));
        this.pu.cool.value = smooth(HOUR, 6 * DAY, since);
        const L = this.luminosity(t);
        this.pu.flare.value = L;

        // The disc in the shader of the hole forms with the returning gas; the flare follows the fall-back.
        const formed = smooth(this.tmin, this.tmin + 30 * DAY, t);
        const u = this.hole.u;
        u.discGain.value = formed * (0.3 + 1.4 * L);
        u.discOut.value = 18 + 30 * formed;
        u.discTime.value = p * 5;
        this.hole.frame(e);
        u.halo.value.setRGB(0.55, 0.68, 1.0).multiplyScalar(0.55 * L);
        u.haloR.value = 18;
        this.pathFade.value = 0.45 * keyed([[0, 1], [26, 1], [38, 0.6], [46, 0]], p);
        this.ringFade.value = keyed([[-3 * HOUR, 0], [-1.8 * HOUR, 1], [0.3 * HOUR, 1], [1.5 * HOUR, 0]], t);

        // The camera: above the falling star with the hole behind it, then wide to frame the hole and all the
        // debris, then in to the new disc.
        const kStar = smooth(20, 28, p), kHole = smooth(42, 47, p);
        this.target.copy(this.c).lerp(box.centre, kStar).multiplyScalar(Math.pow(1 - kHole, 4));
        const starLog = keyed([[0, 0.3], [8, 0.55], [14, 0.85], [19, 1.2], [24, 1.55], [30, 1.9]], p);
        const holeLog = keyed([[42, 2.1], [47, 2.0], [56, 2.1], [65, 2.4]], p);
        // Fit the box in the narrower side of the screen (a phone held upright).
        const aspect = e.width && e.height ? e.width / e.height : 1.6;
        const fit = 1.5 / (Math.tan(25 * Math.PI / 180) * Math.min(1, aspect));
        const upright = 0.5 * Math.max(0, -Math.log10(aspect));
        this.goal = (starLog * (1 - kStar) + Math.log10(Math.max(6, box.radius * fit)) * kStar) * (1 - kHole) +
            holeLog * kHole + upright * (1 - kStar * (1 - kHole));
        if (this.wrote && e.dir.distanceToSquared(this.wrote) > 1e-8) this.turned = true;
        if (!this.turned) {
            const azStar = Math.atan2(this.c.z, this.c.x);
            const near = 1 - smooth(20, 30, p);
            const az = near * (azStar + 0.12) + (1 - near) * keyed([[20, 1.2], [40, 1.9], [65, 2.4]], p);
            const el = keyed([[0, 0.25], [16, 0.3], [27, 0.8], [40, 1.1], [44, 0.95], [50, 0.5], [65, 0.45]], p);
            this.dir.set(Math.cos(el) * Math.cos(az), Math.sin(el), Math.cos(el) * Math.sin(az));
            e.dir.copy(this.dir);
            this.wrote = this.wrote || new THREE.Vector3();
            this.wrote.copy(this.dir);
        }
        return this.target;
    }

    autoLog() { return this.goal; }

    /** A box round the hole and a sample of the debris (or the star before it comes apart): centre and radius. */
    bounds() {
        const b = this.box || (this.box = {centre: new THREE.Vector3(), radius: 1, lo: new THREE.Vector3(),
                                           hi: new THREE.Vector3()});
        b.lo.set(0, 0, 0);
        b.hi.set(0, 0, 0);
        b.length = RSTAR * 2;
        if (this.t <= T_FREE) {
            b.lo.min(this.c);
            b.hi.max(this.c);
        } else {
            let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
            const pos = this.pos;
            for (let i = 0; i < this.N; i += 23) {
                const x = pos[i * 3], y = pos[i * 3 + 1], z = pos[i * 3 + 2];
                x0 = Math.min(x0, x); x1 = Math.max(x1, x);
                y0 = Math.min(y0, y); y1 = Math.max(y1, y);
                z0 = Math.min(z0, z); z1 = Math.max(z1, z);
            }
            b.length = Math.hypot(x1 - x0, y1 - y0, z1 - z0);
            b.lo.set(Math.min(0, x0), Math.min(0, y0), Math.min(0, z0));
            b.hi.set(Math.max(0, x1), Math.max(0, y1), Math.max(0, z1));
        }
        b.centre.copy(b.lo).add(b.hi).multiplyScalar(0.5);
        b.radius = b.lo.distanceTo(b.hi) / 2;
        return b;
    }

    clock(p) {
        const t = timeAt(p);
        return (t < 0 ? '\u2212' : '+') + this.th.span(Math.abs(t));
    }

    rate(speed, p) { return this.th.perSecond(this.th.span(rateAt(p) * speed)); }

    stage(p) { return stageAt(STARTS, timeAt(p)); }

    labels(p) {
        const ky = this.th.lang === 'ky', out = [];
        const t = timeAt(p);
        const cam = this.th.engine.camera;
        if (t < -0.2 * HOUR && cam.position.distanceTo(this.c) > 12) {
            out.push({pos: this.c, text: ky ? 'жылдыз' : 'звезда'});
        }
        if (t < 20 * DAY) out.push({pos: this.holeAt, text: ky ? 'кара тешик' : 'чёрная дыра'});
        if (this.ringFade.value > 0.5) out.push({pos: this.ringAt, text: ky ? 'ташкын радиусу' : 'приливный радиус'});
        return out;
    }
}
