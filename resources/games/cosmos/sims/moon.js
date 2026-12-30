/* «Код Вселенной», scenario: the birth of the Moon (the giant-impact hypothesis). Units: Earth radii and seconds.
 *
 * About 4.5 billion years ago Theia, a body the size of Mars (0.53 Earth radii), hits the young Earth at about 45°
 * and 10 km/s (Canup & Asphaug 2001, Canup 2004). Rock melts and boils; a plume of vapour and debris is thrown out
 * along the tangent. Every piece then moves on its own Kepler orbit around the Earth (GM = 3.986·10¹⁴ m³/s²):
 * pieces whose orbit dips below the surface fall back, the rest make a hot disc. Collisions and gas pressure damp
 * the eccentricity of the disc within about a day; here e(t) = e₀·exp(−t/τ) with the angular momentum kept, so each
 * orbit settles on the circle of radius p = a(1 − e²). Inside the Roche limit (≈ 2.9 Earth radii for rock) tides tear
 * clumps apart and the disc stays a ring; outside it the debris gathers into moonlets and then into the Moon, at
 * 3.5–4 Earth radii, within months to a hundred years (Salmon & Canup 2012). Tides then push the Moon out: the
 * Earth's spin is braked, the day grows from about 5 hours to 24, and the Moon is now 60 Earth radii away
 * (384 400 km) and still leaves by 3.8 cm a year (lunar laser ranging).
 *
 * Every orbit is analytic (Kepler's equation solved in the vertex shader), so any moment can be shown at once.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {glow, lineMaterial} from '../level.js';
import {random, gauss, byTier, stageAt, smooth} from '../theatre.js';

const R_EARTH = 6.371e6;
export const MU = 3.986e14 / Math.pow(R_EARTH, 3);   // GM of the Earth in Earth radii³ per s²
const YEAR = 3.15576e7;
const R_THEIA = 0.53;
const R_MOON = 0.2727;
const ROCHE = 2.9;
const A_MOON0 = 3.8;
const A_MOON_NOW = 60.27;
const T_NOW = 4.5e9 * YEAR;
const V_IMPACT = 10e3 / R_EARTH;                     // 10 km/s in Earth radii per second
const CONTACT = 1 + R_THEIA;
const ANGLE = Math.PI / 4;                           // where Theia touches (the impact parameter gives 45°)
const TAU = 8 * 3600;                                // damping of the eccentricity of the disc, s
const CAP = 1500;                                    // orbits are drawn at most this many model seconds per second
const MOONLETS = 8;

// Playback seconds → seconds since the impact: minutes, hours, years, billions of years.
const TIMELINE = [
    [0, -2700, 'lin'], [8, 0, 'lin'], [12, 600, 'log'], [20, 3 * 3600, 'log'], [28, 3 * 86400, 'log'],
    [36, YEAR, 'log'], [42, 300 * YEAR, 'log'], [48, 3e7 * YEAR, 'log'], [56, 1e9 * YEAR, 'lin'], [62, T_NOW, '']
];
const STARTS = [0, 8, 12, 20, 28, 41, 46, 60];

export const stages = [
    {ru: 'Около 4,5 млрд лет назад. Молодая Земля ещё раскалена, а к ней летит Тейя — планета размером с Марс.',
     ky: 'Болжол менен 4,5 млрд жыл мурун. Жаш Жер али кызуу, ага Марстай чоңдуктагы Тейя планетасы учуп келет.'},
    {ru: 'Удар по касательной, под углом около 45°, на скорости 10 км/с. Камень плавится и превращается в пар.',
     ky: 'Тейя Жерге 45° жантайыңкы бурч менен 10 км/с ылдамдыкта тийет. Тоо тектер эрип, бууга айланат.'},
    {ru: 'Облако раскалённого пара и обломков летит вдоль касательной. Большая часть падает обратно на Землю.',
     ky: 'Кызуу буу менен сыныктардын булуту жаныма боюнча учат. Анын көбү кайра Жерге кулайт.'},
    {ru: 'Остальное остаётся на орбите, и за сутки собирается горячий диск. Ближе 2,9 радиуса Земли (предел Роша) ' +
         'приливы не дают ему слипнуться.',
     ky: 'Калганы орбитада калып, бир суткада ысык дискке чогулат. Жердин 2,9 радиусунан жакын (Рош чеги) ' +
         'ташкын күчтөрү анын биригишине жол бербейт.'},
    {ru: 'За пределом Роша обломки слипаются в комья, а те — в Луну. На это уходит от месяцев до сотни лет.',
     ky: 'Рош чегинен сыртта сыныктар кесектерге, алар Айга биригет. Буга бир нече айдан жүз жылга чейин кетет.'},
    {ru: 'Луна родилась в 3,8 радиуса Земли и покрыта океаном магмы. Он застывает десятки миллионов лет.',
     ky: 'Ай Жердин 3,8 радиусундай аралыкта жаралып, магма океаны менен капталган. Ал он миллиондогон жылда катат.'},
    {ru: 'Сутки тогда длились около 5 часов. Приливы отодвигают Луну, а вращение Земли замедляется.',
     ky: 'Ал кезде сутка 5 саатка жакын болгон. Ташкын күчтөрү Айды алыстатып, Жердин айланышы жайлайт.'},
    {ru: 'Сегодня Луна в 60 радиусах Земли (384 400 км) и удаляется на 3,8 см в год. Сутки — 24 часа.',
     ky: 'Бүгүн Ай Жерден 60 радиус (384 400 км) алыстыкта жана жылына 3,8 смге алыстайт. Сутка — 24 саат.'}
];

export const note = {
    ru: 'Гипотеза гигантского столкновения — главное объяснение рождения Луны: её подтверждают изотопы в образцах ' +
        '«Аполлонов», почти такие же, как на Земле. Размеры частиц и ход времени упрощены.',
    ky: 'Чоң кагылышуу гипотезасы — Айдын жаралышынын негизги түшүндүрмөсү: аны «Аполлон» алып келген үлгүлөрдөгү ' +
        'Жердикине дээрлик окшош изотоптор ырастайт. Бөлүкчөлөрдүн өлчөмү жана убакыт жөнөкөйлөтүлгөн.'
};

/** Blackbody colour (linear, peak 1) and a brightness that grows with the temperature. */
export const HEAT = /* glsl */`
vec3 cz_bb(float T) {
    float t = clamp(T, 800.0, 40000.0) / 100.0;
    vec3 c;
    c.r = t <= 66.0 ? 1.0 : clamp(1.2930 * pow(max(t - 60.0, 1e-3), -0.1332), 0.0, 1.0);
    c.g = t <= 66.0 ? clamp(0.3901 * log(t) - 0.6318, 0.0, 1.0)
                    : clamp(1.1298 * pow(max(t - 60.0, 1e-3), -0.0755), 0.0, 1.0);
    c.b = t >= 66.0 ? 1.0 : (t <= 19.0 ? 0.0 : clamp(0.5432 * log(max(t - 10.0, 1e-3)) - 1.1963, 0.0, 1.0));
    return c * c;
}
float cz_glowOf(float T) { return min(pow(max(T / 2200.0, 1e-6), 3.0), 9.0); }
`;

/** Kepler's equation: (r, true anomaly) for the semi-major axis a, eccentricity e < 1 and mean anomaly M. */
export const KEPLER = /* glsl */`
vec2 cz_kepler(float a, float e, float M) {
    M = mod(M + PI, PI2) - PI;
    float E = M + 0.85 * e * sign(sin(M));
    for (int i = 0; i < 7; i++) E -= (E - e * sin(E) - M) / max(1.0 - e * cos(E), 0.02);
    float nu = 2.0 * cz_atan(sqrt(1.0 + e) * sin(0.5 * E), sqrt(max(1.0 - e, 1e-6)) * cos(0.5 * E));
    return vec2(a * (1.0 - e * cos(E)), nu);
}
`;

/** A planet without a map: crust broken into plates with glowing cracks, molten seas, later oceans or a map. */
const BODY = {
    vertex: /* glsl */`
uniform vec3 impactDir;
uniform float splash;
uniform float wave;
varying vec3 vLocal;
varying vec3 vNormalW;
varying vec3 vWorld;
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv;
    vec3 n = normalize(position);
    vLocal = n;
    float al = acos(clamp(dot(n, impactDir), -1.0, 1.0));
    // A crater of the splash and a ring wave that runs round the planet.
    float h = splash * (-0.045 * exp(-cz_sq(al / 0.55)) + 0.035 * exp(-cz_sq((al - wave) / 0.2)));
    vec3 p = position * (1.0 + h);
    vec4 w = modelMatrix * vec4(p, 1.0);
    vWorld = w.xyz;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform vec3 sunDir;
uniform vec3 impactDir;
uniform vec3 seed;
uniform vec3 crustTint;
uniform float heat;
uniform float heatNew;
uniform float front;
uniform float hot;
uniform float hotR;
uniform float ocean;
uniform float mapMix;
uniform float time;
uniform sampler2D map;
varying vec3 vLocal;
varying vec3 vNormalW;
varying vec3 vWorld;
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${HEAT}
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    vec3 V = normalize(cameraPosition - vWorld);
    float ndl = dot(N, sunDir);
    float sun = max(ndl, 0.0);
    vec3 P = normalize(vLocal);
    vec3 q = P * 2.3 + seed;
    float al = acos(clamp(dot(P, impactDir), -1.0, 1.0));
    // Fresh heat of the impact spreads from the impact point.
    float h = max(heat, heatNew * smoothstep(front + 0.35, front - 0.35, al));
    float plates = cz_fbm(q);
    float c1 = abs(cz_noise(q * 3.1 + 4.0) + 0.35 * cz_noise(q * 7.0));
    float c2 = abs(cz_noise(q * 8.3 - 2.0));
    float crack = 1.0 - smoothstep(0.0, 0.02 + 0.13 * h, c1);
    crack = max(crack, (1.0 - smoothstep(0.0, 0.03 + 0.05 * h, c2)) * 0.55);
    float flow = cz_fbm(q * 1.7 + vec3(0.0, time * 0.035, time * 0.02));
    float melt = smoothstep(0.35, 0.75, h + 0.45 * flow + 0.15 * plates);
    // Lava of 1300-1500 K in the cracks, a white-hot sea near the impact.
    float spot = hot * exp(-cz_sq(al / max(hotR, 0.05)));
    float T = mix(1250.0, 1600.0, h) + 400.0 * flow * melt + spot * 2300.0;
    vec3 lava = cz_bb(T) * cz_glowOf(T);
    float rock = 0.55 + 0.9 * (plates + 0.5);
    vec3 albedo = crustTint * rock;
    vec3 lit = albedo * (0.012 + 1.25 * sun) * (1.0 - melt);
    vec3 glowC = lava * (crack * (1.0 - melt) * (0.3 + 0.7 * h) + melt * (0.55 + 0.7 * (flow + 0.5)));
    // Hot rock is darker towards the limb (the light comes through less of the hot layer).
    float ndv = max(dot(N, V), 0.0);
    vec3 color = lit + glowC * (0.55 + 0.45 * ndv);
    // Later: water covers the cooled crust, volcanic islands stay.
    float land = smoothstep(0.08, 0.16, plates + 0.1 * cz_noise(q * 6.0));
    vec3 sea = mix(vec3(0.010, 0.035, 0.09), albedo * 0.8, land);
    vec3 wet = sea * (0.01 + 1.3 * sun);
    vec3 H = normalize(sunDir + V);
    wet += vec3(1.0, 0.9, 0.75) * pow(max(dot(N, H), 0.0), 60.0) * 0.3 * sun * (1.0 - land);
    wet += crack * land * cz_bb(1300.0) * 0.08;
    color = mix(color, wet, ocean);
    // Today: the map.
    vec3 m = texture2D(map, vUv).rgb;
    float d = mix(sun, sqrt(sun), 0.2);
    vec3 today = m * (0.008 + 1.45 * d);
    color = mix(color, today, mapMix);
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The air of a planet seen from outside: a rim on a slightly larger back face. */
const HALO = {
    vertex: /* glsl */`
varying vec3 vNormalW;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 w = modelMatrix * vec4(position, 1.0);
    vWorld = w.xyz;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform vec3 sunDir;
uniform vec3 hotColor;
uniform vec3 airColor;
uniform float hot;
uniform float strength;
varying vec3 vNormalW;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    vec3 V = normalize(cameraPosition - vWorld);
    float rim = pow(clamp(1.0 + dot(N, V), 0.0, 1.0), 5.0);
    float side = smoothstep(-0.3, 0.5, dot(N, sunDir));
    vec3 color = (airColor * side + hotColor * hot) * rim * strength;
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The debris: each point on its own Kepler orbit, positions from the clock alone. */
const DEBRIS = {
    vertex: /* glsl */`
attribute vec4 orb;     // p, e0, argument of periapsis, mean anomaly at launch
attribute vec4 life;    // launch time, time it falls back, damping constant c, kind (0 falls back, 1 ring, 2 moonlet)
attribute vec4 look;    // inclination, node, size, seed
attribute vec2 clump;   // moonlet, log10 of the time it starts to gather
uniform float tNow;
uniform float tOrb;
uniform float tau;
uniform float mu;
uniform vec4 moonlet[${MOONLETS}];
uniform float pixel;
uniform float maxSize;
uniform float gain;
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
${KEPLER}
${HEAT}
#include <logdepthbuf_pars_vertex>
void hide() { gl_PointSize = 0.0; gl_Position = vec4(2.0, 2.0, 2.0, 1.0); vAlpha = 0.0; vColor = vec3(0.0); }
void main() {
    float dt = tNow - life.x;
    if (dt <= 0.0 || tNow > life.y) { hide(); return; }
    float dto = max(tOrb - life.x, 0.0);
    float kind = life.w;
    float p = orb.x, e = orb.y;
    float M;
    if (kind > 0.5) {
        // The disc: the eccentricity is damped, the angular momentum (p) kept; the phase follows the faster orbit.
        float k = exp(-dt / tau);
        e = orb.y * k;
        float np = sqrt(mu / (p * p * p));
        M = orb.w + np * (dto - life.z * tau * 0.5 * (1.0 - exp(-2.0 * dto / tau)));
    } else {
        float a0 = p / max(1.0 - e * e, 1e-4);
        M = orb.w + sqrt(mu / (a0 * a0 * a0)) * dto;
    }
    float a = p / max(1.0 - e * e, 1e-4);
    vec2 rn = cz_kepler(a, e, M);
    float ang = rn.y + orb.z;
    vec3 v = vec3(rn.x * cos(ang), 0.0, rn.x * sin(ang));
    // The plane of the orbit, tilted about its node line.
    vec3 axis = vec3(cos(look.y), 0.0, sin(look.y));
    float ci = cos(look.x), si = sin(look.x);
    v = v * ci + cross(axis, v) * si + axis * dot(axis, v) * (1.0 - ci);
    float lt = log(max(tNow, 1.0)) / 2.302585;
    float alpha = smoothstep(0.0, 40.0, dt);
    float T;
    float size = look.z;
    vec3 h3 = fract(sin(vec3(look.w * 91.7, look.w * 47.3, look.w * 13.9)) * 43758.5453) - 0.5;
    if (kind < 0.5) {
        T = 1500.0 + 2300.0 * exp(-dt / 300.0);
        alpha *= 1.0 - smoothstep(life.y - 90.0, life.y, tNow);
        // Vapour expands and thins out.
        size *= 1.0 + min(dt / 600.0, 1.2);
    } else {
        T = 1750.0 + 2800.0 * exp(-dt / 5000.0) + 250.0 * exp(-dt / 3e6);
        if (kind < 1.5) {
            // Inside the Roche limit the ring lasts, then spreads away.
            alpha *= 1.0 - smoothstep(8.8, 10.1, lt);
        } else {
            int k = int(clump.x + 0.5);
            vec4 m = moonlet[k];
            float w = smoothstep(clump.y, clump.y + 0.9, lt);
            float spread = mix(0.32, 0.07, w) * (1.0 - 0.6 * m.w);
            vec3 target = m.xyz + h3 * spread * 2.0;
            // Gather along the orbit: angle and radius move to the moonlet's.
            float r0 = length(v.xz), a0 = cz_atan(v.z, v.x);
            float r1 = length(target.xz), a1 = cz_atan(target.z, target.x);
            float da = mod(a1 - a0 + PI, PI2) - PI;
            float aa = a0 + da * w, rr = mix(r0, r1, w);
            v = vec3(rr * cos(aa), mix(v.y, target.y, w), rr * sin(aa));
            alpha *= 1.0 - smoothstep(0.55, 1.0, m.w);
            size *= 1.0 + 0.5 * w;
        }
    }
    vec4 mv = modelViewMatrix * vec4(v, 1.0);
    float d = max(-mv.z, 1e-6);
    float px = size * pixel / d;
    float shown = clamp(px, 1.0, maxSize);
    alpha *= clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    vAlpha = alpha * gain;
    vColor = cz_bb(T) * cz_glowOf(T) * (kind < 0.5 ? (look.z > 0.04 ? 0.05 : 0.2) : 0.55);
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
    float g = exp(-r2 * 4.0) + 0.1 * exp(-r2 * 1.2);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The smooth light of the disc: density in rings, clumps sheared by the Keplerian flow. */
const DISC = {
    vertex: /* glsl */`
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 w = modelMatrix * vec4(position, 1.0);
    vWorld = w.xyz;
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform float tOrb;
uniform float mu;
uniform float inner;
uniform float outer;
uniform float temp;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${HEAT}
void main() {
    #include <logdepthbuf_fragment>
    float r = length(vWorld.xz);
    float ang = cz_atan(vWorld.z, vWorld.x);
    float n = sqrt(mu / max(r * r * r, 1e-3));
    float psi = ang - n * tOrb;
    vec3 s = vec3(r * 2.6, cos(psi) * 1.6, sin(psi) * 1.6);
    float clumps = cz_fbm(s) + 0.5 * cz_noise(s * 3.0 + 5.0);
    float lanes = 1.0;
    clumps += 0.35 * cz_noise(vec3(r * 9.0, cos(psi) * 5.0, sin(psi) * 5.0));
    float body = exp(-cz_sq((r - 2.3) / 0.9)) * smoothstep(1.02, 1.3, r);
    float rest = exp(-cz_sq((r - 3.9) / 1.1)) * smoothstep(6.0, 4.5, r);
    float roche = smoothstep(2.75, 3.05, r);
    float dens = (body * inner * (1.0 - roche * 0.5) + rest * outer * roche) * lanes * max(0.0, 0.55 + 0.9 * clumps);
    float T = temp - 300.0 * smoothstep(1.5, 5.0, r);
    vec3 color = cz_bb(T) * cz_glowOf(T) * dens * 0.22;
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Piecewise timeline: playback second → model seconds, and model seconds per playback second. */
export function timeline(frames, p) {
    if (p <= frames[0][0]) return [frames[0][1], (frames[1][1] - frames[0][1]) / (frames[1][0] - frames[0][0])];
    for (let i = 1; i < frames.length; i++) {
        const a = frames[i - 1], b = frames[i];
        if (p <= b[0]) {
            const k = (p - a[0]) / (b[0] - a[0]);
            if (a[2] === 'log') {
                const t = a[1] * Math.pow(b[1] / a[1], k);
                return [t, t * Math.log(b[1] / a[1]) / (b[0] - a[0])];
            }
            return [a[1] + (b[1] - a[1]) * k, (b[1] - a[1]) / (b[0] - a[0])];
        }
    }
    return [frames[frames.length - 1][1], 0];
}

/** Orbit in the plane (x, z) from a launch at radius r, angle phi with radial and along-the-orbit speeds. */
function orbitFrom(r, phi, vr, vt) {
    const c = Math.cos(phi), s = Math.sin(phi);
    const rx = r * c, rz = r * s;
    const vx = vr * c - vt * s, vz = vr * s + vt * c;
    const k = vr * vr + vt * vt - MU / r, rv = r * vr;
    const ex = (k * rx - rv * vx) / MU, ez = (k * rz - rv * vz) / MU;
    const e = Math.hypot(ex, ez);
    const w = e > 1e-6 ? Math.atan2(ez, ex) : phi;
    const nu = phi - w;
    const E = 2 * Math.atan2(Math.sqrt(Math.max(1 - e, 0)) * Math.sin(nu / 2), Math.sqrt(1 + e) * Math.cos(nu / 2));
    const p = (r * vt) * (r * vt) / MU;
    return {p, e, w, M: E - e * Math.sin(E)};
}

/** Seconds from mean anomaly M (launch) to the moment the orbit comes down to the surface (r = 1). */
function fallTime(o) {
    const q = o.p / (1 + o.e);
    if (o.e >= 0.999 || q >= 1) return Infinity;
    const nu = Math.acos(Math.max(-1, Math.min(1, (o.p - 1) / o.e)));
    const E = 2 * Math.atan2(Math.sqrt(1 - o.e) * Math.sin(nu / 2), Math.sqrt(1 + o.e) * Math.cos(nu / 2));
    const Mhit = 2 * Math.PI - (E - o.e * Math.sin(E));
    const a = o.p / (1 - o.e * o.e);
    let dM = Mhit - o.M;
    while (dM <= 0) dM += 2 * Math.PI;
    while (dM > 2 * Math.PI) dM -= 2 * Math.PI;
    return dM / Math.sqrt(MU / (a * a * a));
}

/** Radius of the Moon's orbit (Earth radii) at t seconds after the impact: fast at first, slow later. */
function moonOrbit(t) {
    return A_MOON0 + (A_MOON_NOW - A_MOON0) * Math.pow(Math.max(t, 0) / T_NOW, 0.35);
}

/** Length of the day in hours: the Earth's spin pays for the Moon's angular momentum (∝ √a). */
function dayHours(a) {
    return 5 + 19 * (Math.sqrt(a) - Math.sqrt(A_MOON0)) / (Math.sqrt(A_MOON_NOW) - Math.sqrt(A_MOON0));
}

/** Where Theia slides along after the touch: angle round the Earth. */
function theiaAngle(t) {
    return ANGLE + (t > 0 ? 0.95 * (1 - Math.exp(-t / 700)) : 0);
}

export function starfield(th, n, radius, seed) {
    const rand = random(seed);
    const pos = new Float32Array(n * 3), tint = new Float32Array(n * 3), size = new Float32Array(n);
    for (let i = 0; i < n; i++) {
        const u = 2 * rand() - 1, a = rand() * Math.PI * 2, s = Math.sqrt(1 - u * u);
        pos.set([radius * s * Math.cos(a), radius * u, radius * s * Math.sin(a)], i * 3);
        const b = Math.pow(rand(), 3.5) * 0.9 + 0.08, warm = rand();
        tint.set([b * (0.85 + 0.25 * warm), b * (0.85 + 0.1 * warm), b * (1.1 - 0.35 * warm)], i * 3);
        size[i] = radius * (0.0016 + 0.0028 * rand());
    }
    const pts = th.points(pos, tint, size, {maxSize: 3, gain: 1});
    pts.renderOrder = -5;
    return pts;
}

/** Fits a sphere of radius R in the view (log10 of the camera distance), portrait screens included. */
export function fitLog(th, R) {
    const aspect = th.engine.camera.aspect || 1;
    return Math.log10(R / (Math.tan(25 * Math.PI / 180) * Math.min(1, aspect)));
}

export default class MoonBirth {
    constructor(theatre) {
        this.th = theatre;
        this.duration = TIMELINE[TIMELINE.length - 1][0];
        this.camera = {log: 1.0, min: 0.2, max: 3.0, dir: [0.28, 0.5, 1]};
        this.bloom = 0.8;
        this.unit = R_EARTH;
        this.far = 4e4;
        this.sunDir = new THREE.Vector3(-0.62, 0.32, 0.72).normalize();
        this.target = new THREE.Vector3();
        this.v = new THREE.Vector3();
        this.theiaPos = new THREE.Vector3();
        this.moonPos = new THREE.Vector3();
        this.contact = new THREE.Vector3(Math.cos(ANGLE), 0, Math.sin(ANGLE));
    }

    async build() {
        const th = this.th, scene = th.scene;
        const seg = byTier(th, [64, 112, 160]);
        this.table();
        th.scene.add(starfield(th, byTier(th, [1800, 2600, 3500]), 6000, 41));

        const body = (opts) => new THREE.ShaderMaterial({
            vertexShader: BODY.vertex, fragmentShader: BODY.fragment,
            uniforms: {
                sunDir: {value: this.sunDir}, impactDir: {value: opts.impact || new THREE.Vector3(1, 0, 0)},
                splash: {value: 0}, wave: {value: 0}, seed: {value: new THREE.Vector3(...opts.seed)},
                crustTint: {value: new THREE.Color(...opts.tint)}, heat: {value: opts.heat}, heatNew: {value: 0},
                front: {value: 0}, hot: {value: 0}, hotR: {value: 0.3}, ocean: {value: 0}, mapMix: {value: 0},
                time: th.u.time, map: {value: opts.map}
            }
        });
        // The young Earth; at the end its map of today.
        this.earthMat = body({seed: [3.1, 7.7, 1.3], tint: [0.075, 0.062, 0.055], heat: 0.3,
                              impact: this.contact.clone(), map: th.texture('earth_day', '#2a4a7a')});
        this.earth = new THREE.Mesh(new THREE.SphereGeometry(1, seg, seg / 2), this.earthMat);
        scene.add(this.earth);
        this.halo = new THREE.Mesh(new THREE.SphereGeometry(1.07, seg / 2, seg / 4), new THREE.ShaderMaterial({
            vertexShader: HALO.vertex, fragmentShader: HALO.fragment,
            uniforms: {sunDir: {value: this.sunDir}, hotColor: {value: new THREE.Color(1.0, 0.32, 0.06)},
                       airColor: {value: new THREE.Color(0.25, 0.5, 1.0)}, hot: {value: 0.4}, strength: {value: 1}},
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.BackSide
        }));
        scene.add(this.halo);
        this.theiaMat = body({seed: [11.3, 2.2, 5.9], tint: [0.12, 0.095, 0.075], heat: 0.05,
                              map: th.texture('moon', '#8a8a8a')});
        this.theia = new THREE.Mesh(new THREE.SphereGeometry(R_THEIA, seg * 0.75, seg * 0.375), this.theiaMat);
        scene.add(this.theia);
        this.moonMat = body({seed: [5.5, 1.9, 8.4], tint: [0.11, 0.105, 0.1], heat: 1,
                             map: th.texture('moon', '#8a8a8a')});
        this.moon = new THREE.Mesh(new THREE.SphereGeometry(R_MOON, seg * 0.6, seg * 0.3), this.moonMat);
        scene.add(this.moon);

        // The flash of the impact and the long white-hot glow over the place.
        this.flash = glow({value: 1}, '#fff4e0', 1, 2.2);
        this.burn = glow({value: 1}, '#ffb070', 1, 1.6);
        // Over the curve of the planet, not cut by it.
        this.flash.material.depthTest = false;
        this.burn.material.depthTest = false;
        this.flash.renderOrder = this.burn.renderOrder = 5;
        scene.add(this.burn, this.flash);

        // The disc's smooth light.
        this.discU = {tOrb: {value: 0}, mu: {value: MU}, inner: {value: 0}, outer: {value: 0}, temp: {value: 2500}};
        const ring = new THREE.RingGeometry(1.02, 6.2, 160, 8);
        ring.rotateX(-Math.PI / 2);
        this.disc = new THREE.Mesh(ring, new THREE.ShaderMaterial({
            vertexShader: DISC.vertex, fragmentShader: DISC.fragment, uniforms: this.discU,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
        }));
        this.disc.renderOrder = 1;
        scene.add(this.disc);

        // The Roche limit, dashed; the Moon's orbit while it recedes.
        this.lineFade = {value: 0};
        const dash = [];
        for (let i = 0; i < 120; i++) {
            const a0 = i / 120 * Math.PI * 2, a1 = (i + 0.55) / 120 * Math.PI * 2;
            dash.push(new THREE.Vector3(ROCHE * Math.cos(a0), 0, ROCHE * Math.sin(a0)),
                      new THREE.Vector3(ROCHE * Math.cos(a1), 0, ROCHE * Math.sin(a1)));
        }
        this.roche = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(dash),
                                            lineMaterial(this.lineFade, '#9fc4ff', 0.55));
        scene.add(this.roche);
        this.orbitFade = {value: 0};
        const circle = [];
        for (let i = 0; i < 256; i++) {
            const a = i / 256 * Math.PI * 2;
            circle.push(new THREE.Vector3(Math.cos(a), 0, Math.sin(a)));
        }
        this.orbitLine = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(circle),
                                            lineMaterial(this.orbitFade, '#c8d6ff', 0.35));
        scene.add(this.orbitLine);

        this.makeDebris();
    }

    /** Integrates the drawn clocks along the playback: capped orbit time, the Earth's spin, the Moon's angle. */
    table() {
        const step = 0.01, n = Math.ceil(this.duration / step) + 2;
        this.tOrbT = new Float64Array(n);
        this.spinT = new Float64Array(n);
        this.moonT = new Float64Array(n);
        let to = TIMELINE[0][1], spin = 0, moon = 0;
        for (let i = 0; i < n; i++) {
            const p = i * step;
            this.tOrbT[i] = to;
            this.spinT[i] = spin;
            this.moonT[i] = moon;
            const [t, rate] = timeline(TIMELINE, p + step / 2);
            const dto = Math.min(rate, CAP) * step;
            const a = moonOrbit(t);
            to += dto;
            spin += 2 * Math.PI / (dayHours(a) * 3600) * dto;
            moon += Math.sqrt(MU / (a * a * a)) * dto;
        }
        // Time zero of the impact: the spin is zero then, so the impact point is fixed in the Earth's own frame.
        const i0 = Math.round(8 / step);
        const s0 = this.spinT[i0];
        for (let i = 0; i < n; i++) this.spinT[i] -= s0;
        // The Moon ends up to the right of the Earth as seen from the starting camera.
        this.moonOffset = -0.3 - this.moonT[n - 1];
        this.step = step;
    }

    lookup(arr, p) {
        const s = Math.max(0, p / this.step), i = Math.min(Math.floor(s), arr.length - 2), u = s - i;
        return arr[i] + (arr[i + 1] - arr[i]) * u;
    }

    makeDebris() {
        const th = this.th, rand = random(77);
        const N = byTier(th, [6000, 15000, 30000]);
        const orb = new Float32Array(N * 4), life = new Float32Array(N * 4), look = new Float32Array(N * 4);
        const clump = new Float32Array(N * 2);
        const kms = 1e3 / R_EARTH;
        this.moonletR = [];
        this.moonletA = [];
        this.moonletT = [];
        const mr = random(9);
        for (let k = 0; k < MOONLETS; k++) {
            this.moonletR.push(3.05 + 1.6 * mr());
            this.moonletA.push(mr() * Math.PI * 2);
            // log10 of the seconds when it joins the Moon: from a few years to a hundred.
            this.moonletT.push(8.0 + 1.4 * k / (MOONLETS - 1) + 0.1 * mr());
        }
        for (let i = 0; i < N; i++) {
            const u = rand();
            let o, tL, kind, size, inc = gauss(rand) * 0.06, fall = Infinity, cDamp = 0, k = 0, c0 = 20;
            if (u < 0.28) {
                // Vapour of the plume: up and along, falls back within the hour.
                tL = Math.min(1500, -220 * Math.log(1 - rand() * 0.999));
                const phi = theiaAngle(tL) + gauss(rand) * 0.25 + 0.15;
                const r = 1.0 + 0.12 * rand();
                o = orbitFrom(r, phi, (1.5 + 5.5 * rand()) * kms, (1.0 + 5.5 * rand()) * kms);
                inc = gauss(rand) * 0.45;
                kind = 0;
                size = 0.045 + 0.06 * rand();
            } else if (u < 0.58) {
                // Molten fragments thrown along the arm that come down again after part of an orbit.
                tL = Math.min(2400, -500 * Math.log(1 - rand() * 0.999));
                const phi = theiaAngle(tL) + 0.1 + 1.3 * Math.pow(rand(), 1.5);
                const r = 1.05 + 0.8 * rand();
                const e = (r - 1) / (r + 1) + 0.04 + rand() * 0.5;
                const p = r * (1 - Math.min(e, 0.9));
                o = orbitFrom(r, phi, 0.3 * kms * rand(), Math.sqrt(MU * p) / r);
                kind = 0;
                size = 0.012 + 0.02 * rand();
            } else {
                // Disc: launched at periapsis, will settle on a circle of radius p.
                tL = 120 + Math.min(3000, -700 * Math.log(1 - rand() * 0.999));
                const outside = rand() < 0.45;
                const p = outside ? ROCHE + 0.05 + 2.2 * Math.pow(rand(), 1.3) : 1.25 + (ROCHE - 1.3) * rand();
                const rMin = Math.max(1.03, p / 1.9), rMax = Math.min(p, 2.6);
                const r = rMin + (Math.max(rMin, rMax) - rMin) * rand();
                const phi = theiaAngle(tL) + 0.25 + 1.6 * rand();
                const e0 = p / r - 1;
                o = orbitFrom(r, phi, 0, Math.sqrt(MU * r * (1 + e0)) / r);
                cDamp = 1 - Math.pow(1 - o.e * o.e, 1.5);
                kind = outside ? 2 : 1;
                size = 0.014 + 0.026 * rand();
                if (outside) {
                    // The moonlet nearest in radius, a little scatter.
                    let best = 0, bd = 1e9;
                    for (let m = 0; m < MOONLETS; m++) {
                        const d = Math.abs(this.moonletR[m] - p) + 0.6 * rand();
                        if (d < bd) { bd = d; best = m; }
                    }
                    k = best;
                    c0 = 6.4 + 1.5 * rand();
                }
            }
            if (kind === 0) fall = fallTime(o);
            orb.set([o.p, Math.min(o.e, 0.985), o.w, o.M], i * 4);
            life.set([tL, kind === 0 ? tL + Math.min(fall, 4e4) : 1e30, cDamp, kind], i * 4);
            look.set([inc, rand() * Math.PI * 2, size, rand() * 100], i * 4);
            clump.set([k, c0], i * 2);
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(N * 3), 3));
        g.setAttribute('orb', new THREE.BufferAttribute(orb, 4));
        g.setAttribute('life', new THREE.BufferAttribute(life, 4));
        g.setAttribute('look', new THREE.BufferAttribute(look, 4));
        g.setAttribute('clump', new THREE.BufferAttribute(clump, 2));
        this.moonletU = [];
        for (let k = 0; k < MOONLETS; k++) this.moonletU.push(new THREE.Vector4());
        this.debrisU = {
            tNow: {value: 0}, tOrb: {value: 0}, tau: {value: TAU}, mu: {value: MU}, moonlet: {value: this.moonletU},
            pixel: th.u.pixel, maxSize: {value: 40}, gain: {value: byTier(th, [1.3, 1.0, 0.75])}
        };
        const m = new THREE.ShaderMaterial({
            vertexShader: DEBRIS.vertex, fragmentShader: DEBRIS.fragment, uniforms: this.debrisU,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        });
        this.debris = new THREE.Points(g, m);
        this.debris.frustumCulled = false;
        this.debris.renderOrder = 2;
        this.th.scene.add(this.debris);
    }

    update(p) {
        const [t] = timeline(TIMELINE, p);
        this.t = t;
        const tOrb = this.lookup(this.tOrbT, p);
        const lt = Math.log10(Math.max(t, 1));
        const after = t > 0;

        // The Earth: spin, heat of the impact, cooling, oceans, today.
        const spin = this.lookup(this.spinT, p);
        this.earth.rotation.y = -spin;
        const eu = this.earthMat.uniforms;
        eu.heat.value = after ? 1 - 0.86 * smooth(9.6, 14.6, lt) : 0.3;
        eu.heatNew.value = after ? 1 : 0;
        eu.front.value = after ? 3.4 * (1 - Math.exp(-t / 2500)) : 0;
        eu.hot.value = after ? Math.exp(-t / 1200) * smooth(0, 20, t) : 0;
        eu.hotR.value = 0.2 + 0.7 * (1 - Math.exp(-t / 1800));
        eu.splash.value = after ? (1 - Math.exp(-t / 50)) * Math.exp(-t / 4000) : 0;
        eu.wave.value = 0.25 + 2.9 * (1 - Math.exp(-t / 2500));
        eu.ocean.value = smooth(15.2, 15.65, lt);
        eu.mapMix.value = smooth(16.95, 17.13, lt);
        const hu = this.halo.material.uniforms;
        hu.hot.value = (after ? 0.35 + 0.9 * smooth(0, 300, t) : 0.35) * (1 - smooth(11, 15.3, lt));
        hu.airColor.value.setRGB(0.25, 0.5, 1.0).multiplyScalar(smooth(15.2, 15.7, lt) * 1.1);
        hu.strength.value = 1;

        // Theia: falls in on a straight line, then slides along the surface and melts into the Earth.
        const tu = this.theiaMat.uniforms;
        if (!after) {
            this.theiaPos.set(CONTACT * Math.cos(ANGLE) - V_IMPACT * t, 0, CONTACT * Math.sin(ANGLE));
            this.theia.scale.setScalar(1);
            tu.hot.value = 0.15 * smooth(-200, 0, t);
        } else {
            const a = theiaAngle(t), r = CONTACT - 0.62 * smooth(0, 1300, t);
            this.theiaPos.set(r * Math.cos(a), 0, r * Math.sin(a));
            this.theia.scale.setScalar(Math.max(1e-3, Math.pow(1 - smooth(0, 1700, t), 0.7)));
            tu.hot.value = smooth(0, 30, t);
        }
        this.theia.visible = t < 1700;
        this.theia.position.copy(this.theiaPos);
        tu.impactDir.value.copy(this.theiaPos).negate().normalize();
        tu.hotR.value = 0.5 + 1.5 * smooth(0, 400, t);
        tu.heat.value = after ? 0.4 + 0.6 * smooth(0, 300, t) : 0.05;
        // The impact point keeps its place on the spinning Earth.
        this.v.copy(this.contact).applyAxisAngle(THREE.Object3D.DEFAULT_UP, -spin);

        const cam = this.th.engine.camera;
        const fl = after ? Math.exp(-t / 45) * smooth(0, 2, t) : 0;
        this.flash.position.copy(this.v).multiplyScalar(1.05);
        this.flash.scale.setScalar(0.3 + 2.0 * smooth(0, 40, t));
        this.flash.material.uniforms.intensity.value = 1.5 * fl;
        this.flash.visible = fl > 1e-3;
        const bl = after ? Math.exp(-t / 2400) * smooth(0, 30, t) : 0;
        this.burn.position.copy(this.v).multiplyScalar(1.1);
        this.burn.scale.setScalar(1.2 + 0.8 * smooth(0, 3000, t));
        this.burn.material.uniforms.intensity.value = 0.22 * bl;
        this.burn.visible = bl > 1e-3;
        this.bloom = 0.75 + 0.5 * fl;

        // The debris and the disc.
        const du = this.debrisU;
        du.tNow.value = t;
        du.tOrb.value = tOrb;
        this.discU.tOrb.value = tOrb;
        const formed = smooth(3.9, 5.0, lt);
        this.discU.inner.value = after ? formed * (1 - smooth(8.9, 10.1, lt)) : 0;
        this.discU.outer.value = after ? formed * (1 - smooth(6.6, 8.6, lt)) : 0;
        this.discU.temp.value = 1950 + 1300 * (1 - smooth(4.0, 7.5, lt));
        this.disc.visible = this.discU.inner.value + this.discU.outer.value > 1e-3;
        this.lineFade.value = after ? smooth(4.2, 4.8, lt) * (1 - smooth(10.2, 10.9, lt)) : 0;
        this.roche.visible = this.lineFade.value > 1e-3;

        // Moonlets on their circles, then one by one into the Moon.
        const aMoon = moonOrbit(t);
        const thM = this.lookup(this.moonT, p) + this.moonOffset;
        this.moonPos.set(aMoon * Math.cos(thM), 0, aMoon * Math.sin(thM));
        let mass = 0;
        for (let k = 0; k < MOONLETS; k++) {
            const r = this.moonletR[k];
            const a = this.moonletA[k] + Math.sqrt(MU / (r * r * r)) * tOrb;
            const w = smooth(this.moonletT[k] - 0.5, this.moonletT[k], lt);
            const da = Math.atan2(Math.sin(thM - a), Math.cos(thM - a));
            const aa = a + da * w, rr = r + (aMoon - r) * w;
            this.moonletU[k].set(rr * Math.cos(aa), 0, rr * Math.sin(aa), w);
            mass += smooth(this.moonletT[k] - 0.15, this.moonletT[k] + 0.05, lt) / MOONLETS;
        }
        this.moonMass = mass;
        this.moon.visible = mass > 0.01;
        this.moon.position.copy(this.moonPos);
        this.moon.scale.setScalar(Math.max(0.05, Math.cbrt(mass)));
        // Tidally locked: the same side to the Earth.
        this.moon.rotation.y = -thM - Math.PI;
        const mu = this.moonMat.uniforms;
        mu.heat.value = 1 - smooth(10.0, 15.2, lt);
        mu.hot.value = 0.4 * (1 - smooth(9.4, 11, lt));
        mu.hotR.value = 3.2;
        mu.impactDir.value.set(0, 1, 0);
        mu.mapMix.value = smooth(15.2, 16.4, lt);
        this.orbitLine.scale.setScalar(aMoon);
        this.orbitFade.value = smooth(12.0, 13.2, lt);
        this.orbitLine.visible = this.orbitFade.value > 1e-3;

        // Camera: both bodies, the impact, the disc, then the Moon's way out.
        const k0 = smooth(5.5, 8.6, p);
        this.target.copy(this.theiaPos).multiplyScalar(0.45).lerp(this.contact, k0);
        const k1 = smooth(11, 19, p);
        this.target.multiplyScalar(1 - k1);
        const k2 = smooth(45, 58, p);
        this.target.addScaledVector(this.moonPos, 0.5 * k2);
        return this.target;
    }

    autoLog(p) {
        const th = this.th;
        const span = Math.max(1.6, (CONTACT * Math.cos(ANGLE) + V_IMPACT * 2700 + R_THEIA + 1) * 0.55);
        const start = fitLog(th, span);
        const impact = fitLog(th, 2.0);
        const disc = fitLog(th, 5.6);
        let log;
        if (p < 9) log = start + (impact - start) * smooth(4, 8.6, p);
        else if (p < 30) log = impact + (disc - impact) * smooth(10, 22, p);
        else {
            const far = fitLog(th, Math.max(5.6, moonOrbit(this.t || 0) * 0.56 + 1.4));
            log = disc + (far - disc) * smooth(44, 50, p);
        }
        return log;
    }

    clock(p) {
        const [t] = timeline(TIMELINE, p);
        return (t < 0 ? '\u2212' : '+') + this.th.span(Math.abs(t));
    }

    rate(speed, p) {
        const [, rate] = timeline(TIMELINE, Math.min(p, this.duration - 1e-3));
        return this.th.perSecond(this.th.span(rate * speed));
    }

    stage(p) { return stageAt(STARTS, p); }

    labels(p) {
        const ky = this.th.lang === 'ky', out = [];
        const t = this.t || 0;
        let earth = ky ? 'Жер' : 'Земля';
        if (p > 45) {
            const h = dayHours(moonOrbit(t));
            earth += ky ? ' · сутка ' + this.th.num(h, 0) + ' саат' : ' · сутки ' + this.th.num(h, 0) + ' ч';
        }
        out.push({pos: this.earthLabel || (this.earthLabel = new THREE.Vector3(0, 1.05, 0)), text: earth});
        if (t < 120) out.push({pos: this.theiaPos, text: 'Тейя'});
        if (this.roche.visible && this.lineFade.value > 0.5) {
            this.rocheLabel = this.rocheLabel || new THREE.Vector3(0, 0, ROCHE);
            out.push({pos: this.rocheLabel, text: ky ? 'Рош чеги' : 'предел Роша'});
        }
        if (this.moon.visible && this.moonMass > 0.5) {
            let moon = ky ? 'Ай' : 'Луна';
            if (p > 59.5) moon += ' · 384\u00a0400 ' + (ky ? 'км' : 'км');
            out.push({pos: this.moonPos, text: moon});
        }
        return out;
    }
}
