/* «Код Вселенной»: what the camera sees up close. A level draws its objects as they look from afar: a star is a
 * point, a black hole a mark, a nebula a glow. When the camera comes to one of them, a close view takes over in a
 * scene of its own with the object at the origin (no jitter at any distance): a star as a sphere of its real radius
 * and colour with its companions on their real orbits and its known planets, a black hole with its disc and the
 * bending of light, the centre of the Galaxy with the stars that circle Sgr A*, star clusters, nebulae and far
 * galaxies by their real sizes and shapes.
 */
import * as THREE from 'three';
import {core, glow, line, random, gauss, scene, radec, disposeTree} from './level.js';
import {MATH, CLIP, NOISE} from './shaders.js';
import {BH} from './sims/blackhole.js';
import {makeGalaxy, galaxyDisc, particleMaterial, particles} from './galaxy.js';

const LY = core.LY;
const AU = core.AU;
const R_SUN = core.R_SUN;
const PC = 3.0856775814913673e16;
const AU_LY = AU / LY;
const R_EARTH = 6.371e6;
// The Galactic Centre in the model is 26 000 light-years away: 1″ there is this many astronomical units.
const AU_PER_ARCSEC_GC = 26000 / 3.26156;

// ---------------------------------------------------------------- real data

/** Stars measured directly (interferometry, eclipses, asteroseismology): radius in solar radii, temperature K. */
export const MEASURED = {
    'Alpha Centauri A': [1.2234, 5790], 'Alpha Centauri B': [0.8632, 5260], 'Proxima Centauri': [0.1542, 3042],
    'Sirius': [1.711, 9940], 'Sirius B': [0.0081, 25000], 'Procyon': [2.048, 6530], 'Procyon B': [0.01234, 7740],
    "Barnard's Star": [0.187, 3134], 'Wolf 359': [0.144, 2800], 'Epsilon Eridani': [0.735, 5084],
    'Tau Ceti': [0.793, 5344], '61 Cygni A': [0.665, 4526], '61 Cygni B': [0.595, 4077], 'Vega': [2.36, 9602],
    'Altair': [1.79, 7700], 'Arcturus': [25.4, 4286], 'Capella': [11.98, 4970], 'Aldebaran': [45.1, 3910],
    'Betelgeuse': [764, 3600], 'Rigel': [78.9, 12100], 'Antares': [680, 3660], 'Spica': [7.47, 25300],
    'Pollux': [9.06, 4666], 'Deneb': [203, 8525], 'Polaris': [37.5, 6015], 'Canopus': [71, 7350],
    'Fomalhaut': [1.842, 8590], 'Regulus': [3.5, 12460], 'TRAPPIST-1': [0.1192, 2566], 'Luyten 726-8 A': [0.14, 2670],
    'Luyten 726-8 B': [0.14, 2650], 'Lalande 21185': [0.392, 3547], 'Ross 128': [0.197, 3192],
    'Kapteyn\u2019s Star': [0.291, 3550], 'Gliese 581': [0.299, 3480], 'Eta Carinae': [240, 9400]
};

/**
 * Pairs on their measured visual orbits (Pourbaix 2016, Bond 2017, Girard 2000, Torres 2015): the second member
 * circles the first; a in arcseconds, the parallax in arcseconds turns it into astronomical units. Members missing in
 * the catalogue (both stars of Capella and Spica are one point in it) come with their own radius and temperature.
 */
export const SYSTEMS = [
    {members: [{en: 'Alpha Centauri A', mass: 1.0788}, {en: 'Alpha Centauri B', mass: 0.9092}],
     orbit: {P: 79.91, T: 1875.66, e: 0.5179, a: 17.66, i: 79.20, node: 205.01, peri: 231.65},
     parallax: 0.7474, ra: 219.9, dec: -60.834},
    {members: [{en: 'Sirius', mass: 2.063}, {en: 'Sirius B', mass: 1.018}],
     orbit: {P: 50.128, T: 1994.571, e: 0.59142, a: 7.4957, i: 136.336, node: 45.40, peri: 149.161},
     parallax: 0.37921, ra: 101.287, dec: -16.716},
    {members: [{en: 'Procyon', mass: 1.478}, {en: 'Procyon B', mass: 0.592}],
     orbit: {P: 40.84, T: 1967.97, e: 0.40, a: 4.271, i: 31.1, node: 97.3, peri: 92.2},
     parallax: 0.2846, ra: 114.825, dec: 5.225},
    {members: [{en: 'Capella', mass: 2.569},
               {en: 'Capella Ab', ru: 'Капелла Ab', ky: 'Капелла Ab', mass: 2.483, R: 8.83, T: 5730}],
     orbit: {P: 104.0217 / 365.25, T: 2000.0, e: 0.0, a: 0.05647, i: 137.21, node: 40.52, peri: 0},
     parallax: 0.0762, ra: 79.172, dec: 45.998},
    {members: [{en: 'Spica', mass: 11.43},
               {en: 'Spica B', ru: 'Спика B', ky: 'Спика B', mass: 7.21, R: 3.74, T: 20900}],
     orbit: {P: 4.0145 / 365.25, T: 2000.0, e: 0.067, a: 0.00156, i: 63, node: 0, peri: 255},
     parallax: 0.0130, ra: 201.298, dec: -11.161}
];

const BY_MEMBER = {};
SYSTEMS.forEach((s) => s.members.forEach((m) => { BY_MEMBER[m.en] = s; }));

export function systemOf(en) { return BY_MEMBER[en] || null; }

/**
 * Where each member of a system stands at a decimal year, in astronomical units from the first member, in
 * equatorial axes: {en: [x, y, z]}.
 */
export function memberOffsets(sys, year) {
    const rel = core.orbitOnSky(sys.orbit, year);
    const b = core.skyBasis(sys.ra, sys.dec);
    const k = 1 / sys.parallax;
    const v = [0, 1, 2].map((i) => (rel[0] * b.north[i] + rel[1] * b.east[i] + rel[2] * b.los[i]) * k);
    const out = {};
    out[sys.members[0].en] = [0, 0, 0];
    out[sys.members[1].en] = v;
    return out;
}

/** The largest separation of a pair (AU): the apastron of its relative orbit. */
export function systemSize(sys) { return sys.orbit.a / sys.parallax * (1 + sys.orbit.e); }

/** A star's radius (solar radii), temperature (K) and absolute magnitude from what is known of it. */
export function starOf(en, info) {
    const m = MEASURED[en];
    const T = m ? m[1] : (info && info.temp) || 5772;
    const R = m ? m[0] : core.starRadius(info && info.absmag !== undefined ? info.absmag : 4.83, T);
    const lum = R * R * Math.pow(T / 5772, 4);
    const absmag = m || !info || info.absmag === undefined ? 4.74 - 2.5 * Math.log10(lum) - core.bolometric(T)
        : info.absmag;
    return {R: R, T: T, absmag: absmag, measured: !!m};
}

// The stars that circle Sgr A* (Gillessen et al. 2017; S2 by GRAVITY 2020): a in arcseconds, years.
const S_STARS = [
    ['S2', 0.1255, 0.8839, 134.18, 226.94, 65.51, 2002.33, 16.00],
    ['S1', 0.595, 0.556, 119.14, 342.04, 122.30, 2001.80, 166.0],
    ['S8', 0.404, 0.803, 74.37, 315.43, 346.70, 1983.64, 92.9],
    ['S12', 0.299, 0.888, 33.56, 230.10, 317.90, 1995.59, 58.9],
    ['S13', 0.264, 0.425, 24.70, 74.50, 245.20, 2004.86, 49.0],
    ['S14', 0.288, 0.976, 100.59, 226.38, 334.59, 2000.12, 55.3],
    ['S38', 0.1416, 0.8201, 171.1, 101.06, 17.99, 2003.19, 19.2],
    ['S55', 0.1078, 0.7209, 150.1, 325.5, 331.5, 2009.31, 12.80]
];

/** Black holes: mass in solar masses; the disc is seen as the Event Horizon Telescope saw it (face-on for Sgr A*). */
const HOLES = {
    sgr: {mass: 4.297e6, tPeak: 3400, discOut: 12, discPow: 3.0, gain: 0.9, jet: 0, ra: 266.4168, dec: -29.0078},
    m31: {mass: 1.4e8, tPeak: 3000, discOut: 10, discPow: 3.2, gain: 0.6, jet: 0, ra: 10.6847, dec: 41.2690},
    m87: {mass: 6.5e9, tPeak: 3600, discOut: 14, discPow: 3.0, gain: 1.0, jet: 0.35, ra: 187.7059, dec: 12.3911,
          axis: [288, 17]},
    cena: {mass: 5.5e7, tPeak: 3800, discOut: 12, discPow: 3.2, gain: 0.8, jet: 0.3, ra: 201.365, dec: -43.019,
           axis: [55, 50]},
    cyg: {mass: 21.2, tPeak: 9000, discOut: 30, discPow: 2.6, gain: 1.3, jet: 0, ra: 299.5903, dec: 35.2016}
};

/**
 * Nebulae and clusters of the Galaxy level: diameter in light-years and the shape drawn up close.
 * Shapes: emission, open (cluster), globular, planetary (ring, bipolar, shell), snr (shell, crab), dark.
 */
const DEEP = {
    'Orion Nebula': [24, 'emission'], 'Pleiades': [43, 'open', {n: 1000, blue: 1, reflection: 1}],
    'Hyades': [36, 'open', {n: 400, old: 1}], 'Crab Nebula': [11, 'crab'], 'Eagle Nebula': [70, 'emission', {pillars: 1}],
    'Lagoon Nebula': [110, 'emission'], 'Carina Nebula': [230, 'emission', {eta: 1}], 'Ring Nebula': [1.3, 'ring'],
    'Helix Nebula': [2.9, 'ring'], "Cat's Eye Nebula": [0.4, 'shell'], 'Omega Nebula': [40, 'emission'],
    'Trifid Nebula': [42, 'emission', {lanes: 1}], 'Rosette Nebula': [130, 'emission', {hollow: 1}],
    'Horsehead Nebula': [3.5, 'dark', {horse: 1}], 'Flame Nebula': [12, 'emission', {lanes: 1}],
    'Veil Nebula': [110, 'snr'], 'North America Nebula': [100, 'emission'], 'Dumbbell Nebula': [1.44, 'bipolar'],
    'Owl Nebula': [0.9, 'shell'], 'Butterfly Nebula': [2, 'bipolar'], 'Praesepe': [23, 'open', {n: 1000, old: 1}],
    'Double Cluster': [70, 'open', {n: 600, blue: 1, double: 1}], 'Wild Duck Cluster': [23, 'open', {n: 2900}],
    'Jewel Box': [20, 'open', {n: 100, blue: 1, red: 1}], 'Ptolemy Cluster': [25, 'open', {n: 80}],
    'Butterfly Cluster': [12, 'open', {n: 80, blue: 1}], 'Christmas Tree Cluster': [20, 'open', {n: 120, blue: 1}],
    'Coalsack': [60, 'dark'], 'Rho Ophiuchi Cloud': [14, 'dark', {reflection: 1}], 'California Nebula': [100, 'emission'],
    'Heart Nebula': [200, 'emission', {hollow: 1}], 'Bubble Nebula': [10, 'bubble'], 'Vela Supernova Remnant': [100, 'snr'],
    'Cassiopeia A': [10, 'snr'], "Tycho's Supernova Remnant": [20, 'snr'],
    'Omega Centauri': [150, 'globular', {n: 1, rh: 25}], '47 Tucanae': [120, 'globular', {n: 0.8, rh: 14}],
    'M13': [145, 'globular', {n: 0.6, rh: 10}]
};

/** Far galaxies of the cosmic web level with their real place, size and turn: [en, ru, ky, ra, dec, Mly, kind,
 * diameter in thousands of light-years, position angle, inclination, hole]. */
export const FAMOUS = [
    ['M87', 'M87 (Дева A)', 'M87 (Суй-Сулуу A)', 187.7059, 12.3911, 53.5, 'elliptical', 120, 0, 0, 'm87'],
    ['Sombrero Galaxy', 'Галактика Сомбреро', 'Сомбреро галактикасы', 189.9976, -11.6231, 31.1, 'sombrero', 49, 90, 84, null],
    ['Whirlpool Galaxy', 'Галактика Водоворот', 'Иримжи галактикасы', 202.4696, 47.1952, 28, 'grand', 76, 163, 22, null],
    ['Pinwheel Galaxy', 'Галактика Вертушка', 'Айлампа галактикасы', 210.8024, 54.3489, 20.9, 'grand', 170, 39, 18, null],
    ["Bode's Galaxy", 'Галактика Боде', 'Боде галактикасы', 148.8882, 69.0653, 11.8, 'andromeda', 90, 157, 59, null],
    ['Cigar Galaxy', 'Галактика Сигара', 'Сигара галактикасы', 148.9685, 69.6797, 11.4, 'starburst', 37, 65, 82, null],
    ['Centaurus A', 'Центавр A', 'Центавр A', 201.365, -43.019, 12.4, 'cena', 60, 115, 0, 'cena'],
    ['Sculptor Galaxy', 'Галактика Скульптор', 'Скульптор галактикасы', 11.888, -25.288, 11.4, 'flocculent', 90, 52, 76, null],
    ['NGC 1300', 'NGC 1300', 'NGC 1300', 49.9208, -19.4111, 61, 'barred', 110, 106, 50, null],
    ['Southern Pinwheel Galaxy', 'Южная Вертушка', 'Түштүк Айлампа', 204.2538, -29.8658, 15, 'barred', 55, 45, 24, null]
];

/** Hubble photographs of far galaxies (NASA, public domain; docs/COSMOS-LICENSES.md): texture, its width and height
 * in diameters of the galaxy. Each is turned so that the major axis is level and the near side is down. */
const PHOTOS = {
    'M87': ['gal_m87', 1.75, 1.577], 'Sombrero Galaxy': ['gal_m104', 1.428, 0.8],
    'Whirlpool Galaxy': ['gal_m51', 1.611, 0.944], "Bode's Galaxy": ['gal_m81', 1.187, 0.807],
    'Cigar Galaxy': ['gal_m82', 1.271, 0.965], 'NGC 1300': ['gal_n1300', 1.039, 0.614]
};

/** Andromeda from afar (Swift's ultraviolet mosaic, NASA, public domain): texture, width and height in diameters. */
export const ANDROMEDA_PHOTO = ['gal_m31', 1.108, 0.485];

/** Whether the object (by its English name) is seen from afar as a photograph. */
export function hasPhoto(en) { return en === 'Andromeda Galaxy' || PHOTOS[en] !== undefined; }

// ---------------------------------------------------------------- shaders

const STAR_SURFACE = {
    vertex: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vLocal = normalize(position);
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
uniform vec3 color;
uniform float time;
uniform float fade;
uniform float cells;
uniform float spots;
uniform float seed;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
vec3 cz_hash3(vec3 p) {
    p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
    return fract(sin(p) * 43758.5453);
}
// Distances to the nearest and the second nearest of random points, one per unit cell (Worley).
vec2 cz_cells(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    float d1 = 8.0, d2 = 8.0;
    for (int x = -1; x <= 1; x++) for (int y = -1; y <= 1; y++) for (int z = -1; z <= 1; z++) {
        vec3 o = vec3(float(x), float(y), float(z));
        vec3 r = o + cz_hash3(i + o) - f;
        float d = dot(r, r);
        if (d < d1) { d2 = d1; d1 = d; } else if (d < d2) d2 = d;
    }
    return vec2(sqrt(d1), sqrt(d2));
}
void main() {
    #include <logdepthbuf_fragment>
    float mu = max(dot(normalize(vNormal), normalize(-vPos)), 0.0);
    float limb = 1.0 - 0.6 * (1.0 - mu) - 0.2 * (1.0 - mu * mu);
    vec3 q = vLocal * cells + vec3(seed);
    vec3 drift = vec3(time * 0.02, time * 0.015, -time * 0.01);
    float g = cz_fbm(q + drift);
    // Granules of about a thousand kilometres show only when the camera is close to the surface.
    vec3 q2 = vLocal * cells * 14.0 + vec3(seed * 2.3);
    float fine = 1.0 - smoothstep(0.1, 0.3, length(fwidth(q2)));
    if (fine > 0.0) {
        // Cells of hot rising gas with dark lanes of sinking gas between them.
        vec3 p2 = q2 + drift * 4.0;
        vec2 w = cz_cells(p2 + 0.45 * vec3(cz_noise(p2 * 0.7), cz_noise(p2 * 0.7 + 5.2), cz_noise(p2 * 0.7 + 9.4)));
        float cell = smoothstep(0.0, 0.45, w.y - w.x) * (1.2 - 0.75 * w.x) * (0.8 + 0.4 * cz_noise(p2 * 2.3));
        g = mix(g, 0.2 * g + 0.8 * cell, fine);
    }
    float sp = smoothstep(0.42, 0.56, cz_fbm(vLocal * 3.0 + vec3(seed * 1.7))) * spots;
    float c = 0.78 + (0.5 + 0.5 * fine) * g - 0.55 * sp;
    // The limb is cooler: a little redder than the middle of the disc.
    vec3 tone = mix(color * vec3(1.0, 0.72, 0.52), color, limb);
    // Filling the screen, the surface is shown dimmer, as through a solar filter, so the granules stay seen.
    tone *= mix(vec3(1.0), vec3(0.85, 0.6, 0.3), 0.8 * fine);
    gl_FragColor = vec4(tone * c * limb * 0.95 * (1.0 - 0.25 * fine) * fade, fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A planet lit by its star at the origin of the close view. */
const PLANET_LIT = {
    vertex: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vLocal = normalize(position);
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
uniform vec3 light;
uniform vec3 lightColor;
uniform vec3 base;
uniform vec3 band;
uniform float gas;
uniform float fade;
uniform float seed;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 n = normalize(vNormal);
    vec3 l = normalize(light - vPos);
    float d = max(dot(n, l), 0.0);
    float t;
    if (gas > 0.5) t = 0.5 + 0.5 * sin(vLocal.y * 14.0 + cz_noise(vLocal * 3.0 + seed) * 2.5);
    else t = smoothstep(-0.2, 0.4, cz_fbm(vLocal * 4.0 + seed));
    vec3 c = mix(base, band, t);
    float rim = pow(1.0 - max(dot(n, normalize(-vPos)), 0.0), 3.0) * 0.25;
    vec3 col = c * lightColor * (d * 0.95 + 0.03) + lightColor * rim * d * gas;
    gl_FragColor = vec4(col * fade, fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Stars of a cluster or of the centre of the Galaxy as points: brightness from the absolute magnitude and the
 * distance to the camera at this frame (as on the level of the nearest stars). */
const SWARM = {
    vertex: /* glsl */`
attribute float absmag;
attribute vec3 tint;
uniform float pixel;
uniform float unitPc;
uniform float limit;
uniform float gain;
uniform float fade;
varying vec3 vColor;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    float pc = max(length(mv.xyz) * unitPc, 1e-9);
    float m = absmag + 5.0 * log(pc / 10.0) / 2.302585;
    float flux = min(pow(10.0, -0.4 * (m - limit)), 1e6);
    if (flux < 0.03 || fade < 0.002) { gl_PointSize = 0.0; gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    float size = clamp(2.2 * pow(flux, 0.28), 1.6, 12.0);
    float bright = clamp(flux * 0.35, 0.0, 1.0) * smoothstep(0.03, 0.4, flux);
    vColor = tint * (bright + 0.3 * max(0.0, log(max(flux, 1.0)))) * gain * fade;
    gl_PointSize = size * pixel;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vColor;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float core = exp(-r2 * 14.0);
    float halo = exp(-sqrt(r2) * 5.0) * 0.3;
    gl_FragColor = vec4(vColor * (core + halo), 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A thin disc of hot gas seen from afar (beyond the reach of the bending of light): T ∝ r^−3/4. */
const FLAT_DISC = {
    vertex: /* glsl */`
varying vec2 vXY;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vXY = position.xy;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec2 vXY;
uniform float rIn;
uniform float rOut;
uniform float tIn;
uniform float time;
uniform float fade;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
vec3 cz_planck(float T) {
    vec3 lam = vec3(0.61, 0.55, 0.465);
    vec3 x = vec3(14388.0) / (lam * max(T, 300.0));
    vec3 x0 = vec3(14388.0) / (lam * 6500.0);
    vec3 b = (exp(x0) - 1.0) / (exp(min(x, vec3(80.0))) - 1.0);
    return b / max(max(b.r, b.g), max(b.b, 1e-12));
}
void main() {
    #include <logdepthbuf_fragment>
    float r = length(vXY);
    if (r < rIn || r > rOut) discard;
    float x = r / rIn;
    float phi = cz_atan(vXY.y, vXY.x);
    float spin = time * pow(x, -1.5);
    float n = cz_noise(vec3(cos(phi - spin) * 3.0, sin(phi - spin) * 3.0, x * 0.8));
    float T = tIn * pow(x, -0.75);
    float edge = smoothstep(rIn, rIn * 1.3, r) * (1.0 - smoothstep(rOut * 0.6, rOut, r));
    float bright = pow(x, -1.6) * (0.75 + 0.5 * n) * edge;
    gl_FragColor = vec4(cz_planck(T) * bright * 2.2 * fade, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

const PHOTO = {
    vertex: /* glsl */`
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec2 vUv;
uniform sampler2D map;
uniform float intensity;
#include <common>
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    gl_FragColor = vec4(texture2D(map, vUv).rgb * intensity, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

// ---------------------------------------------------------------- helpers

/** The year at a share u (0…1) of an orbit taken evenly in the eccentric anomaly: as many points near the
 * periastron, where the star turns fast, as far from it, so the drawn ellipse stays smooth. */
function yearOnOrbit(o, u) {
    const E = u * 2 * Math.PI;
    return o.T + o.P * (E - o.e * Math.sin(E)) / (2 * Math.PI);
}

function focal(e) { return e.height / 2 / Math.tan(e.camera.fov * Math.PI / 360); }

function eqScene(v) { return new THREE.Vector3(v[0], v[2], -v[1]); }

function colorOf(T) { return new THREE.Color(...core.blackBody(T)); }

function nameFor(e, rec) {
    const lang = e.opts && e.opts.strings && e.opts.strings.lang;
    if (e.opts && e.opts.name) return e.opts.name(rec);
    return rec[lang] || rec.ru || rec.en;
}

function swarmMaterial(unitPc, fade) {
    const uniforms = {pixel: {value: 1}, unitPc: {value: unitPc}, limit: {value: 4.0}, gain: {value: 1.1}, fade: fade};
    return new THREE.ShaderMaterial({
        vertexShader: SWARM.vertex, fragmentShader: SWARM.fragment, uniforms: uniforms,
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
    });
}

function swarm(list, mat) {
    const g = new THREE.BufferGeometry();
    const pos = new Float32Array(list.length * 3), mag = new Float32Array(list.length);
    const tint = new Float32Array(list.length * 3);
    list.forEach((s, i) => {
        pos.set(s.p, i * 3);
        mag[i] = s.M;
        tint.set(core.blackBody(s.T), i * 3);
    });
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('absmag', new THREE.BufferAttribute(mag, 1));
    g.setAttribute('tint', new THREE.BufferAttribute(tint, 3));
    const p = new THREE.Points(g, mat);
    p.frustumCulled = false;
    return p;
}

/** Stars of an old population (giants and the brighter dwarfs, what a telescope would pick out). */
function oldStar(rand) {
    const u = rand();
    if (u < 0.06) return {M: -2.5 + rand() * 2.0, T: 3400 + rand() * 600};      // bright red giants
    if (u < 0.42) return {M: -0.5 + rand() * 2.0, T: 4000 + rand() * 900};      // red clump and giants
    if (u < 0.5) return {M: 0.5 + rand() * 0.6, T: 7000 + rand() * 3000};       // horizontal branch
    return {M: 3.5 + rand() * 2.5, T: 5000 + rand() * 1400};                    // turn-off dwarfs
}

/** Stars of a young cluster: many dwarfs, a few hot blue stars. */
function youngStar(rand, blue) {
    const u = rand();
    if (u < 0.04 + 0.04 * blue) return {M: -3.5 + rand() * 3.5, T: 11000 + rand() * 15000};
    if (u < 0.2) return {M: 0.5 + rand() * 1.5, T: 8000 + rand() * 3000};
    if (u < 0.5) return {M: 2.0 + rand() * 2.0, T: 6000 + rand() * 1800};
    return {M: 4.5 + rand() * 4.5, T: 3600 + rand() * 2200};
}

function randomDir(rand) {
    const a = rand() * Math.PI * 2, z = 2 * rand() - 1, s = Math.sqrt(1 - z * z);
    return [s * Math.cos(a), z, s * Math.sin(a)];
}

function seeded(text) {
    let h = 2166136261;
    for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
    return random(h >>> 0);
}

function dotSet() { return {position: [], size: [], tint: []}; }

function pushDot(set, x, y, z, size, c) {
    set.position.push(x, y, z);
    set.size.push(size);
    set.tint.push(c[0], c[1], c[2]);
}

/** A turn that puts the y axis along `axis` (scene vector). */
function frameAlong(axis) {
    const y = axis.clone().normalize();
    const ref = Math.abs(y.y) < 0.9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0);
    const x = new THREE.Vector3().crossVectors(ref, y).normalize();
    const z = new THREE.Vector3().crossVectors(x, y).normalize();
    return new THREE.Matrix4().makeBasis(x, y, z);
}

/** A direction on the sky (position angle from north through east, angle to the line of sight) at ra, dec. */
function skyDirection(ra, dec, pa, toLos) {
    const b = core.skyBasis(ra, dec);
    const P = pa * Math.PI / 180, A = toLos * Math.PI / 180;
    const v = [0, 1, 2].map((i) => (b.north[i] * Math.cos(P) + b.east[i] * Math.sin(P)) * Math.sin(A) -
                                    b.los[i] * Math.cos(A));
    return eqScene(v).normalize();
}

// ---------------------------------------------------------------- a kit: one close view

class Kit {
    constructor(v, o, unit) {
        this.v = v;
        this.e = v.engine;
        this.o = o;
        this.unit = unit;          // metres per scene unit
        this.root = new THREE.Group();
        this.fade = {value: 0};
        this.labels = [];
        this.blockers = [];
        this.mats = [];
    }

    /** Distances (m) where the view is whole and where it is gone. */
    range() { return [1e15, 3e15]; }

    /** Every frame: cam (camera in scene units from the object), dist (m), t (ms). */
    update() {}

    /** Stars of the catalogue to leave out (the close view draws them): {r: light-years}. */
    hidden() { return null; }

    dispose() { disposeTree(this.root); }
}

// ---------------------------------------------------------------- a star and its system

class StarKit extends Kit {
    constructor(v, o) {
        super(v, o, AU);
        this.sys = systemOf(o.en);
        const list = this.sys ? this.sys.members : [{en: o.en}];
        const seg = {low: 48, medium: 72, high: 96}[this.e.tier] || 72;
        this.members = list.map((m) => {
            const obj = this.e.find(m.en);
            const info = obj && obj.info ? obj.info : {};
            const star = m.R ? {R: m.R, T: m.T, absmag: 4.74 - 2.5 * Math.log10(m.R * m.R * Math.pow(m.T / 5772, 4)) -
                core.bolometric(m.T), measured: true} : starOf(m.en, info);
            const color = colorOf(star.T);
            const r = star.R * R_SUN / AU;
            const uniforms = {color: {value: color}, time: {value: 0}, fade: this.fade,
                              cells: {value: star.R > 30 ? 4.0 : star.R > 5 ? 9.0 : 20.0},
                              spots: {value: star.T < 4200 ? 0.6 : star.T < 6500 ? 0.35 : 0.0},
                              seed: {value: (m.en.length * 13.7) % 50}};
            const sphere = new THREE.Mesh(new THREE.SphereGeometry(1, seg, seg / 2), new THREE.ShaderMaterial({
                vertexShader: STAR_SURFACE.vertex, fragmentShader: STAR_SURFACE.fragment, uniforms: uniforms,
                transparent: true
            }));
            sphere.scale.setScalar(r);
            const corona = glow(this.fade, color.clone().lerp(new THREE.Color(1, 1, 1), 0.25), 0.55, 3.2, true);
            const flare = glow(this.fade, color.clone().lerp(new THREE.Color(1, 1, 1), 0.45), 1.0, 3.6);
            this.root.add(sphere, corona, flare);
            return {en: m.en, rec: m, obj: obj, star: star, r: r, sphere: sphere, corona: corona, flare: flare,
                    uniforms: uniforms, pos: new THREE.Vector3(), color: color};
        });
        // Each member's point is as bright as it is beside the brightest one (Sirius B is ten thousand times fainter).
        const brightest = Math.min(...this.members.map((m) => m.star.absmag));
        this.members.forEach((m) => { m.share = Math.max(0.08, Math.pow(10, -0.1 * (m.star.absmag - brightest))); });
        if (this.sys) {
            // The orbit of the companion round the first star, over one period.
            const o = this.sys.orbit, second = this.sys.members[1].en, pts = [];
            for (let i = 0; i <= 256; i++) {
                const v = memberOffsets(this.sys, yearOnOrbit(o, i / 256))[second];
                pts.push(eqScene(v));
            }
            this.orbitLine = line(pts, this.fade, '#7f9fcf', 0.35, false);
            this.orbitLine.frustumCulled = false;
            this.root.add(this.orbitLine);
        }
        this.planets = [];
        this.loadPlanets();
    }

    async loadPlanets() {
        const list = await this.e.data('exoplanets.json');
        if (!Array.isArray(list) || this.disposed) return;
        this.members.forEach((m) => {
            const host = list.find((h) => h.star === m.en);
            if (!host || !host.planets) return;
            const rand = seeded(m.en);
            // The plane of the orbits is not known for most planets: one plane for the whole system.
            const tilt = new THREE.Euler((rand() - 0.5) * 1.2, rand() * Math.PI * 2, (rand() - 0.5) * 0.6);
            const plane = new THREE.Group();
            plane.rotation.copy(tilt);
            this.root.add(plane);
            host.planets.forEach((p) => {
                if (!(p.a > 0)) return;
                const rEarth = p.r > 0 ? p.r : 1.2;
                const gas = rEarth > 3.5;
                const colors = rEarth < 1.7 ? ['#8a7a6a', '#c2a789'] : rEarth < 4 ? ['#7fa6c9', '#b9d3e6']
                    : rEarth < 8 ? ['#4f78c2', '#88aee6'] : ['#c9a77c', '#efdcc0'];
                const uniforms = {light: {value: new THREE.Vector3()}, lightColor: {value: m.color.clone().multiplyScalar(1.15)},
                                  base: {value: new THREE.Color(colors[0])}, band: {value: new THREE.Color(colors[1])},
                                  gas: {value: gas ? 1 : 0}, fade: this.fade, seed: {value: rand() * 40}};
                const mesh = new THREE.Mesh(new THREE.SphereGeometry(1, 32, 16), new THREE.ShaderMaterial({
                    vertexShader: PLANET_LIT.vertex, fragmentShader: PLANET_LIT.fragment, uniforms: uniforms,
                    transparent: true
                }));
                const r = rEarth * R_EARTH / AU;
                mesh.scale.setScalar(r);
                const dot = glow(this.fade, colors[1], 0.5, 2.5);
                const ring = [];
                for (let k = 0; k <= 128; k++) {
                    const a = k / 128 * Math.PI * 2;
                    ring.push(new THREE.Vector3(Math.cos(a) * p.a, 0, Math.sin(a) * p.a));
                }
                const orbit = line(ring, this.fade, '#6f8fbf', 0.35, false);
                const holder = new THREE.Group();
                holder.add(orbit);
                plane.add(holder, mesh, dot);
                this.planets.push({p: p, mesh: mesh, dot: dot, r: r, plane: plane, holder: holder, uniforms: uniforms,
                                   phase: rand(), host: m, text: this.planetName(p.name, m)});
            });
        });
        this.e.wake();
    }

    planetName(name, m) {
        const obj = m.obj;
        if (obj && name.indexOf(m.en) === 0) return (nameFor(this.e, obj) || m.en) + name.slice(m.en.length);
        return name;
    }

    range() {
        const size = this.sys ? systemSize(this.sys) : 0;
        const far = Math.max(4000, size * 30) * AU;
        return [far, far * 3];
    }

    hidden() {
        const size = this.sys ? systemSize(this.sys) : 0;
        return {r: (size * 2 + 400) * AU_LY};
    }

    update(st) {
        const e = this.e;
        const year = core.decimalYear(st.t);
        const off = this.sys ? memberOffsets(this.sys, year) : {[this.o.en]: [0, 0, 0]};
        this.animate = false;
        this.glare = 0;
        this.blockers = [];
        const origin = off[this.o.en] || [0, 0, 0];
        const f = focal(e);
        this.labels = [];
        if (this.orbitLine) {
            this.orbitLine.position.copy(eqScene([-origin[0], -origin[1], -origin[2]]));
            // The line shows while the pair is apart on the screen, not when the camera is at one star.
            const span = systemSize(this.sys) / Math.max(st.cam.length(), 1e-9) * f;
            this.orbitLine.visible = span > 40 && span < e.height * 30;
        }
        this.members.forEach((m) => {
            const o = off[m.en] || [0, 0, 0];
            m.pos.copy(eqScene([o[0] - origin[0], o[1] - origin[1], o[2] - origin[2]]));
            m.sphere.position.copy(m.pos);
            m.corona.position.copy(m.pos);
            m.flare.position.copy(m.pos);
            m.uniforms.time.value = st.time;
            const d = Math.max(st.cam.distanceTo(m.pos), m.r * 1.01);
            const rpx = m.r / d * f;
            // As a point: the size and brightness the catalogue star had at this distance.
            const pc = d * AU / PC;
            const flux = Math.min(Math.pow(10, -0.4 * (m.star.absmag + 5 * Math.log10(pc / 10) - 5)), 1e9);
            const sizePx = Math.min(26, Math.max(3, 2.4 * Math.pow(flux, 0.3))) * (1 + 2.5 * core.smooth(30, 300, flux)) *
                m.share;
            m.flare.scale.setScalar(Math.max(m.r * 1.9, Math.max(3, sizePx) * 0.65 * d / f));
            m.flare.material.uniforms.intensity.value = (0.25 + 1.5 * (1 - core.smooth(3, 40, rpx))) * Math.sqrt(m.share);
            m.corona.scale.setScalar(m.r * 2.8);
            m.corona.material.uniforms.intensity.value = 0.35 * core.smooth(1.5, 8, rpx);
            if (m.sphere.visible !== false && rpx > 1) this.blockers.push({pos: m.pos, r: m.r});
            m.corona.material.uniforms.time.value = st.time;
            m.sphere.visible = rpx > 0.4;
            if (rpx > 25) this.animate = true;
            this.glare = Math.max(this.glare, core.smooth(40, 400, rpx));
            if (!m.obj && rpx < e.height * 0.6) this.labels.push({pos: m.pos, text: nameFor(e, m.rec), off: rpx});
        });
        this.planets.forEach((q) => {
            const host = q.host.pos;
            q.plane.position.copy(host);
            const a = 2 * Math.PI * ((st.t - core.J2000) / 86400000 / q.p.period + q.phase);
            const local = new THREE.Vector3(Math.cos(a) * q.p.a, 0, Math.sin(a) * q.p.a);
            q.mesh.position.copy(local);
            q.dot.position.copy(local);
            const world = local.clone().applyEuler(q.plane.rotation).add(host);
            const d = Math.max(st.cam.distanceTo(world), q.r * 1.01);
            const rpx = q.r / d * f;
            q.dot.scale.setScalar(Math.max(q.r * 1.5, 3.2 * d / f));
            q.dot.material.uniforms.intensity.value = 0.45 * (1 - core.smooth(2, 6, rpx));
            q.mesh.visible = rpx > 0.3;
            // The light in view space: the host star from the camera.
            q.uniforms.light.value.copy(host).sub(st.cam).applyMatrix4(e.camera.matrixWorldInverse);
            const ringPx = q.p.a / Math.max(st.cam.distanceTo(host), 1e-9) * f;
            q.holder.visible = ringPx > 12;
            if (ringPx > 18 && rpx < e.height * 0.6) this.labels.push({pos: world, text: q.text, off: rpx});
        });
    }
}

// ---------------------------------------------------------------- black holes

class Hole {
    /** spec: HOLES entry; unit: metres per scene unit of the kit; normal: scene vector of the disc's axis. */
    constructor(kit, spec, normal) {
        this.kit = kit;
        this.e = kit.e;
        this.spec = spec;
        this.rs = core.horizon(spec.mass);
        this.k = this.rs / kit.unit;                  // the horizon in kit units
        const tier = this.e.tier;
        const pick = (a) => ({low: a[0], medium: a[1], high: a[2]})[tier] || a[1];
        const sky = this.e.texture('sky', '#000');
        this.u = {
            map: {value: sky}, hasMap: {value: 0}, toGal: {value: new THREE.Matrix3()},
            skyGain: {value: 0.5}, starGain: {value: 1},
            steps: {value: pick([56, 90, 120])}, stepK: {value: pick([0.15, 0.095, 0.07])},
            edge: {value: 16}, discGain: {value: spec.gain}, discIn: {value: 3}, discOut: {value: spec.discOut},
            discTime: {value: 0}, tPeak: {value: spec.tPeak}, discPow: {value: spec.discPow},
            jetGain: {value: spec.jet || 0}, farR: {value: 100}, halo: {value: new THREE.Color(0, 0, 0)},
            haloR: {value: 20}, eye: {value: new THREE.Vector3()}, toHole: {value: new THREE.Matrix3()},
            cover: {value: 0}
        };
        const mat = new THREE.ShaderMaterial({
            vertexShader: BH.vertex, fragmentShader: BH.fragment, uniforms: this.u,
            defines: {MAXSTEPS: pick([56, 90, 120]), QUALITY: {low: 0, medium: 1, high: 2}[tier] || 0, EYE: 1},
            side: THREE.DoubleSide, depthWrite: false, depthTest: false, transparent: true, premultipliedAlpha: true,
            blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor
        });
        this.box = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), mat);
        this.box.frustumCulled = false;
        this.box.renderOrder = 20;
        // The hole's own axes: y along the axis of the disc.
        const turn = frameAlong(normal);
        this.toHole = new THREE.Matrix3().setFromMatrix4(turn).transpose();
        const toGal = new THREE.Matrix3();
        const T = [[-0.0548755604, -0.8734370902, -0.4838350155], [0.4941094279, -0.4448296300, 0.7469822445],
                   [-0.8676661490, -0.1980763734, 0.4559837762]];
        toGal.set(T[0][0], T[0][2], -T[0][1], T[1][0], T[1][2], -T[1][1], T[2][0], T[2][2], -T[2][1]);
        // Hole axes → scene → galactic.
        this.u.toGal.value.copy(toGal).multiply(new THREE.Matrix3().setFromMatrix4(turn));
        this.u.toHole.value.copy(this.toHole);
        this.mark = glow(kit.fade, '#ffb26b', 0.6, 3.0);
        kit.root.add(this.mark);
        this.scene = new THREE.Scene();
        this.scene.add(this.box);
        this.tau = 0;
    }

    /** cam: the camera in kit units from the hole; returns the share of the screen job for the box (0 = none). */
    update(cam, st) {
        const d = cam.length() / this.k;                   // in horizons
        const f = focal(this.e);
        this.u.hasMap.value = this.u.map.value.userData.loaded ? 1 : 0;
        this.u.eye.value.copy(cam).multiplyScalar(1 / this.k).applyMatrix3(this.toHole);
        this.u.farR.value = Math.max(d, 1) * 50;
        this.u.cover.value = core.smooth(260, 50, d);
        this.u.edge.value = Math.max(16, this.u.discOut.value * 1.2 + 3);
        // The hole's own time: real time when the clock goes slowly, never faster than the eye can follow.
        const step = st.dt > 0 ? Math.min(st.simDt / (this.rs / 2.99792458e8), st.dt * 8) : 0;
        this.tau += Math.max(step, st.dt * 1.5);
        this.u.discTime.value = this.tau;
        const shadowPx = 5.2 / d * f;
        this.boxOn = shadowPx > 0.7 && this.kit.fade.value > 0.002;
        // The traced box fills much of the screen: half resolution keeps the frames smooth.
        this.half = shadowPx > this.e.height * 0.12;
        if (this.boxOn) this.kit.animate = true;
        // From afar: a faint warm glow where the disc is.
        const size = Math.max(this.spec.discOut * this.k, 4 * cam.length() / f);
        this.mark.scale.setScalar(size);
        this.mark.material.uniforms.intensity.value = 0.55 * (1 - core.smooth(1, 6, shadowPx));
        this.mark.visible = shadowPx < 6;
    }

    draw(renderer, camera) {
        if (!this.boxOn) return;
        renderer.clearDepth();
        if (!this.half) {
            renderer.render(this.scene, camera);
            return;
        }
        // Close to the hole the bending of light is traced for every pixel of the screen: at half the resolution,
        // then spread over the screen (four times fewer rays).
        const prev = renderer.getRenderTarget();
        const size = prev ? HALF_SIZE.set(prev.width, prev.height) : renderer.getDrawingBufferSize(HALF_SIZE);
        const w = Math.max(1, Math.round(size.x / 2)), h = Math.max(1, Math.round(size.y / 2));
        if (!this.rt || this.rt.width !== w || this.rt.height !== h) {
            if (this.rt) this.rt.dispose();
            this.rt = new THREE.WebGLRenderTarget(w, h, {type: THREE.HalfFloatType, depthBuffer: false});
        }
        const clear = renderer.getClearColor(HALF_COLOR), alpha = renderer.getClearAlpha();
        renderer.setRenderTarget(this.rt);
        renderer.setClearColor(0x000000, 0);
        renderer.clear(true, false, false);
        renderer.render(this.scene, camera);
        renderer.setRenderTarget(prev);
        renderer.setClearColor(clear, alpha);
        HALF_QUAD.material.uniforms.map.value = this.rt.texture;
        renderer.render(HALF_SCENE, HALF_CAMERA);
    }

    dispose() {
        disposeTree(this.scene);
        if (this.rt) this.rt.dispose();
    }
}

// The picture of a hole traced at half the resolution, laid over the screen (premultiplied alpha).
const HALF_SIZE = new THREE.Vector2();
const HALF_COLOR = new THREE.Color();
const HALF_CAMERA = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
const HALF_QUAD = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    vertexShader: /* glsl */`
varying vec2 vUv;
void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
}
`,
    fragmentShader: /* glsl */`
varying vec2 vUv;
uniform sampler2D map;
void main() {
    gl_FragColor = texture2D(map, vUv);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`,
    uniforms: {map: {value: null}}, depthTest: false, depthWrite: false, transparent: true, premultipliedAlpha: true,
    blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor
}));
HALF_QUAD.frustumCulled = false;
const HALF_SCENE = new THREE.Scene();
HALF_SCENE.add(HALF_QUAD);

/** Sgr A* and the middle of the Milky Way; the nucleus of Andromeda. Units: light-years. */
class NucleusKit extends Kit {
    constructor(v, o, key) {
        super(v, o, LY);
        this.key = key;
        const spec = HOLES[key];
        // The disc is seen from the Sun face-on, as the Event Horizon Telescope found for Sgr A*.
        const toSun = eqScene(core.skyBasis(spec.ra, spec.dec).los).negate();
        this.hole = new Hole(this, spec, toSun);
        const tier = core.TIERS[this.e.tier];
        const rand = seeded(key);
        const unitPc = 1 / 3.26156;
        this.swarmMat = swarmMaterial(unitPc, this.fade);
        this.mats.push(this.swarmMat);
        const n = Math.floor(tier.stars * (key === 'sgr' ? 0.35 : 0.25));
        this.swarmMat.uniforms.gain.value = 0.75;
        const list = [];
        // The nuclear star cluster: density ∝ r^−1.8 out to 15 light-years, flattened a little.
        for (let i = 0; i < n; i++) {
            const r = 15 * Math.pow(rand(), 1 / 1.2) + 0.02;
            const d = randomDir(rand);
            const s = oldStar(rand);
            list.push({p: [d[0] * r, d[1] * r * 0.8, d[2] * r], M: s.M, T: s.T});
        }
        // Young hot stars in the inner light-year (the clockwise disc of O and B stars, IRS 16).
        for (let i = 0; i < 120; i++) {
            const r = 0.15 + rand() * 1.4, a = rand() * Math.PI * 2;
            list.push({p: [Math.cos(a) * r, gauss(rand) * 0.12 * r, Math.sin(a) * r], M: -4 - rand() * 3,
                       T: 20000 + rand() * 15000});
        }
        this.root.add(swarm(list, this.swarmMat));
        // The stars of the bulge around it, out to a few thousand light-years (density ∝ r^−2): seen one by one
        // from inside, where the particles of the Galaxy level are only a haze.
        const bulge = [];
        for (let i = 0; i < n; i++) {
            const r = 20 + Math.pow(rand(), 1.3) * 2500;
            const d = randomDir(rand);
            const s = oldStar(rand);
            bulge.push({p: [d[0] * r, d[1] * r * 0.55, d[2] * r], M: s.M - 0.6, T: s.T});
        }
        this.bulgeMat = swarmMaterial(unitPc, this.fade);
        this.bulgeMat.uniforms.limit.value = 6.0;
        this.bulgeMat.uniforms.gain.value = 0.8;
        this.mats.push(this.bulgeMat);
        this.root.add(swarm(bulge, this.bulgeMat));
        // From afar the cluster is a bright patch of unresolved stars.
        this.clusterGlow = glow(this.fade, '#ffd9a8', 0.7, 2.4);
        this.clusterGlow.scale.setScalar(12);
        this.root.add(this.clusterGlow);
        if (key === 'sgr') this.buildCentre(rand);
        if (key === 'm31') this.buildDisc(rand, tier);
    }

    /** The stars of Andromeda's disc and bulge one by one (scale length 18 000 light-years, out to 100 000): from
     * inside the galaxy its particles are only a haze. The disc lies as in the sky: position angle 38°, tilt 77°. */
    buildDisc(rand, tier) {
        const spec = HOLES.m31;
        const turn = discTurn(spec.ra, spec.dec, 38, 77);
        const group = new THREE.Group();
        group.matrixAutoUpdate = false;
        group.matrix.copy(turn);
        const list = [];
        const n = Math.floor(tier.stars * 1.5);
        for (let i = 0; i < n; i++) {
            if (rand() < 0.3) {
                const r = Math.abs(gauss(rand)) * 4000 + 50, d = randomDir(rand), st = oldStar(rand);
                list.push({p: [d[0] * r, d[1] * r, d[2] * r * 0.7], M: st.M - 0.6, T: st.T});
            } else {
                const r = Math.min(100000, -18000 * Math.log(1 - rand() * 0.995)) + 1000, a = rand() * Math.PI * 2;
                const st = rand() < 0.3 ? youngStar(rand, 1) : oldStar(rand);
                list.push({p: [Math.cos(a) * r, Math.sin(a) * r, gauss(rand) * 400], M: st.M, T: st.T});
            }
        }
        this.discMat = swarmMaterial(1 / 3.26156, this.fade);
        // Seen from within the galaxy, its giants and bright dwarfs a few thousand light-years away fill the disc.
        this.discMat.uniforms.limit.value = 12.0;
        this.discMat.uniforms.gain.value = 1.2;
        this.mats.push(this.discMat);
        group.add(swarm(list, this.discMat));
        this.root.add(group);
        // Within the galaxy the bulge is a big soft light round the centre, where its particles are only specks.
        this.bulgeGlow = glow(this.fade, '#ffd2a0', 0, 2.2);
        this.bulgeGlow.scale.setScalar(5000);
        this.root.add(this.bulgeGlow);
    }

    buildCentre(rand) {
        // The stars on their orbits around the hole, in light-years.
        this.sstars = S_STARS.map((s) => {
            const el = {a: s[1] * AU_PER_ARCSEC_GC * AU_LY, e: s[2], i: s[3], node: s[4], peri: s[5], T: s[6], P: s[7]};
            const b = core.skyBasis(HOLES.sgr.ra, HOLES.sgr.dec);
            const at = (year) => {
                const r = core.orbitOnSky(el, year);
                return eqScene([0, 1, 2].map((i) => r[0] * b.north[i] + r[1] * b.east[i] + r[2] * b.los[i]));
            };
            const pts = [];
            for (let k = 0; k <= 360; k++) pts.push(at(yearOnOrbit(el, k / 360)));
            const orbit = line(pts, this.fade, '#7fb0ff', 0.4, false);
            const star = glow(this.fade, '#cfe0ff', 1.6, 3.4);
            this.root.add(orbit, star);
            return {name: s[0], at: at, orbit: orbit, star: star, a: el.a};
        });
        // Gas: the three arms of the minispiral (Sgr A West) and the circumnuclear disc of molecular gas.
        const gas = dotSet(), dust = dotSet();
        const arms = [[0.0, 2.6, 0.9], [2.1, 2.2, -0.7], [4.2, 3.0, 0.5]];
        arms.forEach(([a0, len, bend]) => {
            for (let i = 0; i < 600; i++) {
                const t = rand();
                const a = a0 + t * 2.6;
                const r = 0.4 + t * len;
                const x = Math.cos(a) * r + gauss(rand) * 0.12, z = Math.sin(a) * r + gauss(rand) * 0.12;
                pushDot(gas, x, (t - 0.5) * bend + gauss(rand) * 0.1, z, 0.2 + rand() * 0.25,
                        [0.55, 0.18, 0.32].map((c) => c * (0.1 + rand() * 0.12)));
            }
        });
        for (let i = 0; i < 2600; i++) {
            const r = 5 + rand() * 6 + gauss(rand) * 0.6, a = rand() * Math.PI * 2;
            const x = Math.cos(a) * r, z = Math.sin(a) * r, y = gauss(rand) * 0.35;
            if (rand() < 0.55) pushDot(dust, x, y, z, 0.8 + rand() * 0.8, [0, 0, 0]);
            else pushDot(gas, x, y, z, 0.35 + rand() * 0.4, [0.4, 0.14, 0.12].map((c) => c * (0.08 + rand() * 0.1)));
        }
        const m1 = particleMaterial(this.fade, {maxSize: 40}), m2 = particleMaterial(this.fade, {dark: true, maxSize: 40});
        this.mats.push(m1, m2);
        const tilt = new THREE.Group();
        tilt.rotation.set(0.3, 0.2, 0.15);
        tilt.add(particles(gas, m1), particles(dust, m2));
        this.root.add(tilt);
    }

    // Andromeda's kit holds its whole disc of stars; the Galaxy's centre, the inner few thousand light-years.
    range() { return this.key === 'm31' ? [70000 * LY, 200000 * LY] : [3000 * LY, 9000 * LY]; }

    update(st) {
        const e = this.e;
        const f = focal(e);
        this.mats.forEach((m) => { m.uniforms.pixel.value = e.renderer.getPixelRatio(); });
        this.hole.update(st.cam, st);
        const camD = st.cam.length();
        this.clusterGlow.material.uniforms.intensity.value = 0.7 * core.smooth(10, 60, camD);
        if (this.bulgeGlow) {
            this.bulgeGlow.material.uniforms.intensity.value = 0.3 * core.smooth(8000, 16000, camD) *
                (1 - core.smooth(35000, 60000, camD));
        }
        this.labels = [];
        if (this.sstars) {
            const year = core.decimalYear(st.t);
            this.sstars.forEach((s) => {
                const p = s.at(year);
                s.star.position.copy(p);
                const d = Math.max(st.cam.distanceTo(p), 1e-12);
                s.star.scale.setScalar(5 * d / f);
                const px = s.a / Math.max(camD, 1e-12) * f;
                s.orbit.visible = px > 6 && px < 6000;
                s.star.visible = px > 3;
                if (px > 14) this.labels.push({pos: p, text: s.name});
            });
        }
    }

    draw(renderer, camera) { this.hole.draw(renderer, camera); }

    dispose() {
        super.dispose();
        this.hole.dispose();
    }
}

/** Cygnus X-1: a black hole of 21 solar masses that pulls gas from a blue supergiant. Units: astronomical units. */
class XrayKit extends Kit {
    constructor(v, o) {
        super(v, o, AU);
        const spec = HOLES.cyg;
        // Orbit: 5.6 days, a = 0.2 au; the hole 21.2, the star 40.6 solar masses (Miller-Jones et al. 2021).
        this.P = 5.5998;
        this.a = 0.2;
        this.q = 40.6 / (40.6 + 21.2);
        const b = core.skyBasis(spec.ra, spec.dec);
        // The orbit is seen at 27°: its axis tilted from the line of sight.
        this.axis = eqScene([0, 1, 2].map((i) => b.los[i] * Math.cos(0.47) + b.north[i] * Math.sin(0.47))).normalize();
        this.hole = new Hole(this, spec, this.axis);
        const seg = {low: 48, medium: 72, high: 96}[this.e.tier] || 72;
        const color = colorOf(31000);
        this.starR = 22.2 * R_SUN / AU;
        this.starU = {color: {value: color}, time: {value: 0}, fade: this.fade, cells: {value: 9}, spots: {value: 0},
                      seed: {value: 7}};
        this.star = new THREE.Mesh(new THREE.SphereGeometry(1, seg, seg / 2), new THREE.ShaderMaterial({
            vertexShader: STAR_SURFACE.vertex, fragmentShader: STAR_SURFACE.fragment, uniforms: this.starU,
            transparent: true
        }));
        // The star fills most of its Roche lobe: drawn longer towards the hole.
        this.star.scale.set(this.starR * 1.12, this.starR, this.starR);
        this.corona = glow(this.fade, '#bcd4ff', 0.6, 3.0, true);
        this.flare = glow(this.fade, '#dce8ff', 1.2, 3.6);
        const turn = frameAlong(this.axis);
        this.plane = new THREE.Group();
        this.plane.matrixAutoUpdate = false;
        this.plane.matrix.copy(turn);
        this.discU = {rIn: {value: 30 * this.hole.k}, rOut: {value: 0.045}, tIn: {value: 2.2e5}, time: {value: 0},
                      fade: this.fade};
        const disc = new THREE.Mesh(new THREE.RingGeometry(30 * this.hole.k, 0.045, 128, 1), new THREE.ShaderMaterial({
            vertexShader: FLAT_DISC.vertex, fragmentShader: FLAT_DISC.fragment, uniforms: this.discU,
            transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending
        }));
        disc.rotation.x = -Math.PI / 2;
        this.plane.add(disc);
        // The stream of gas from the star to the disc.
        const rand = seeded('cyg');
        this.stream = dotSet();
        for (let i = 0; i < 700; i++) {
            const t = Math.pow(rand(), 0.7);
            const ang = 1.2 * t;
            const r = (1 - t) * (this.a - this.starR * 0.9) + t * 0.04;
            pushDot(this.stream, Math.cos(ang) * r, gauss(rand) * 0.003, Math.sin(ang) * r, 0.0025 + rand() * 0.003,
                    [0.35, 0.45, 0.8].map((c) => c * (0.4 + 0.6 * t)));
        }
        this.streamMat = particleMaterial(this.fade, {maxSize: 20});
        this.mats.push(this.streamMat);
        this.streamGroup = new THREE.Group();
        this.streamGroup.add(particles(this.stream, this.streamMat));
        this.plane.add(this.streamGroup);
        this.root.add(this.star, this.corona, this.flare, this.plane);
        this.starName = 'HDE 226868';
    }

    range() { return [60 * AU, 200 * AU]; }

    update(st) {
        const e = this.e;
        const f = focal(e);
        this.mats.forEach((m) => { m.uniforms.pixel.value = e.renderer.getPixelRatio(); });
        const phase = ((st.t - core.J2000) / 86400000 / this.P) * Math.PI * 2;
        // The hole is at the origin; the star circles it at the distance a in the plane of the orbit.
        const local = new THREE.Vector3(Math.cos(phase) * this.a, 0, Math.sin(phase) * this.a);
        const p = local.clone().applyMatrix4(this.plane.matrix);
        this.star.position.copy(p);
        this.star.lookAt(0, 0, 0);
        this.star.rotateY(Math.PI / 2);
        this.corona.position.copy(p);
        this.flare.position.copy(p);
        this.streamGroup.rotation.y = -phase;
        this.starU.time.value = st.time;
        this.discU.time.value = st.time * 0.6;
        const d = Math.max(st.cam.distanceTo(p), this.starR);
        const rpx = this.starR / d * f;
        this.corona.scale.setScalar(this.starR * 2.8);
        this.corona.material.uniforms.intensity.value = 0.35 * core.smooth(1.5, 8, rpx);
        this.flare.scale.setScalar(Math.max(this.starR * 1.9, 40 * d / f));
        this.flare.material.uniforms.intensity.value = 0.25 + 1.5 * (1 - core.smooth(3, 40, rpx));
        this.blockers = [{pos: p, r: this.starR}];
        this.hole.update(st.cam, st);
        this.labels = rpx < e.height * 0.5 && st.cam.length() < 30 ? [{pos: p, text: this.starName}] : [];
    }

    draw(renderer, camera) { this.hole.draw(renderer, camera); }

    dispose() {
        super.dispose();
        this.hole.dispose();
    }
}

// ---------------------------------------------------------------- clusters and nebulae (units: light-years)

class DeepKit extends Kit {
    constructor(v, o, spec) {
        super(v, o, LY);
        this.size = spec[0];
        this.shape = spec[1];
        this.opt = spec[2] || {};
        const tier = core.TIERS[this.e.tier];
        const rand = seeded(o.en);
        this.rand = rand;
        this.k = tier.stars / 16000;
        this.glowSet = dotSet();
        this.darkSet = dotSet();
        this.stars = [];
        this.lights = [];
        const R = this.size / 2;
        const builder = {
            globular: () => this.globular(R), open: () => this.open(R), emission: () => this.emission(R),
            ring: () => this.planetary(R, 'ring'), shell: () => this.planetary(R, 'shell'),
            bipolar: () => this.planetary(R, 'bipolar'), snr: () => this.remnant(R, false),
            crab: () => this.remnant(R, true), dark: () => this.dark(R), bubble: () => this.bubble(R)
        }[this.shape];
        if (builder) builder();
        const turn = new THREE.Group();
        if (this.shape === 'ring') {
            // The Ring and the Helix are seen from the Earth almost along their axis.
            const sun = this.e.convert(new THREE.Vector3(), 3, o.level, new THREE.Vector3());
            const axis = sun.sub(o.pos(new THREE.Vector3()));
            turn.quaternion.setFromRotationMatrix(frameAlong(axis));
        } else turn.rotation.set(rand() * Math.PI, rand() * Math.PI, rand() * Math.PI);
        this.turn = turn;
        if (this.glowSet.position.length) {
            this.glowMat = particleMaterial(this.fade, {maxSize: 48});
            this.mats.push(this.glowMat);
            turn.add(particles(this.glowSet, this.glowMat));
        }
        if (this.darkSet.position.length) {
            this.darkMat = particleMaterial(this.fade, {dark: true, maxSize: 64});
            this.mats.push(this.darkMat);
            turn.add(particles(this.darkSet, this.darkMat));
        }
        if (this.stars.length) {
            this.swarmMat = swarmMaterial(1 / 3.26156, this.fade);
            this.swarmMat.uniforms.limit.value = 7.0;
            this.mats.push(this.swarmMat);
            turn.add(swarm(this.stars, this.swarmMat));
        }
        this.lights.forEach((l) => turn.add(l));
        this.root.add(turn);
    }

    range() { return [this.size * 14 * LY, this.size * 40 * LY]; }

    globular(R) {
        const rand = this.rand;
        const n = Math.floor(9000 * this.k * (this.opt.n || 0.5));
        const a = this.opt.rh || 10;       // Plummer radius ≈ half-light radius
        for (let i = 0; i < n; i++) {
            let r = a / Math.sqrt(Math.pow(rand(), -2 / 3) - 1);
            if (r > R) r = rand() * R;
            const d = randomDir(rand);
            const s = oldStar(rand);
            this.stars.push({p: [d[0] * r, d[1] * r, d[2] * r], M: s.M, T: s.T});
        }
        // The unresolved light of the core.
        const core = glow(this.fade, '#ffe2b0', 0.5, 2.4);
        core.scale.setScalar(a * 1.6);
        this.lights.push(core);
    }

    open(R) {
        const rand = this.rand;
        const n = Math.floor((this.opt.n || 300) * Math.min(1.5, 0.6 + this.k * 0.4));
        const centres = this.opt.double ? [[-R * 0.35, 0, 0], [R * 0.35, 0, 0]] : [[0, 0, 0]];
        for (let i = 0; i < n; i++) {
            const c = centres[i % centres.length];
            const r = Math.abs(gauss(rand)) * R * (this.opt.double ? 0.18 : 0.32);
            const d = randomDir(rand);
            const s = this.opt.old ? (rand() < 0.08 ? {M: 0.2 + rand(), T: 4300 + rand() * 500} : youngStar(rand, 0))
                : youngStar(rand, this.opt.blue ? 1 : 0);
            if (this.opt.red && i < 3) { s.M = -5; s.T = 3800; }
            this.stars.push({p: [c[0] + d[0] * r, c[1] + d[1] * r, c[2] + d[2] * r], M: s.M, T: s.T});
        }
        if (this.opt.reflection) {
            // Dust lit by the blue stars (the Pleiades pass through a cloud).
            for (let i = 0; i < 1600; i++) {
                const p = this.stars[Math.floor(rand() * Math.min(this.stars.length, 40))].p;
                pushDot(this.glowSet, p[0] + gauss(rand) * R * 0.08, p[1] + gauss(rand) * R * 0.08,
                        p[2] + gauss(rand) * R * 0.08, R * (0.02 + rand() * 0.05),
                        [0.12, 0.2, 0.42].map((c) => c * (0.3 + rand() * 0.6)));
            }
        }
    }

    emission(R) {
        const rand = this.rand;
        const n = Math.floor(7000 * Math.min(1.6, this.k));
        const blobs = [];
        for (let i = 0; i < 9; i++) {
            blobs.push({c: [gauss(rand) * R * 0.35, gauss(rand) * R * 0.25, gauss(rand) * R * 0.35],
                        s: R * (0.15 + rand() * 0.3)});
        }
        for (let i = 0; i < n; i++) {
            const b = blobs[Math.floor(rand() * blobs.length)];
            let x = b.c[0] + gauss(rand) * b.s, y = b.c[1] + gauss(rand) * b.s, z = b.c[2] + gauss(rand) * b.s;
            if (this.opt.hollow) {
                // A shell blown out by the stars at its middle (Rosette, Heart).
                const d = Math.hypot(x, y, z) || 1, r = R * (0.45 + rand() * 0.5);
                x = x / d * r; y = y / d * r; z = z / d * r;
            }
            const centre = Math.exp(-(x * x + y * y + z * z) / (R * R * 0.08));
            // Hydrogen glows red; oxygen near the hot stars glows blue-green.
            const c = rand() < 0.25 * centre + 0.05 ? [0.25, 0.6, 0.62] : [0.85, 0.2, 0.32];
            pushDot(this.glowSet, x, y, z, R * (0.07 + rand() * 0.16), c.map((v) => v * (0.05 + rand() * 0.1)));
        }
        // Lanes of dust across the glow.
        const lanes = this.opt.lanes ? 3 : 1;
        for (let l = 0; l < lanes; l++) {
            const a = rand() * Math.PI, ca = Math.cos(a), sa = Math.sin(a);
            for (let i = 0; i < 500; i++) {
                const t = (rand() - 0.5) * 2 * R * 0.8, w = gauss(rand) * R * 0.04;
                pushDot(this.darkSet, ca * t - sa * w, gauss(rand) * R * 0.05, sa * t + ca * w, R * (0.04 + rand() * 0.05),
                        [0, 0, 0]);
            }
        }
        if (this.opt.pillars) {
            // The Pillars of Creation: three columns of dust, about four light-years long.
            [[-0.12, 0.6], [0.05, 0.45], [0.2, 0.3]].forEach(([x0, h]) => {
                for (let i = 0; i < 400; i++) {
                    const t = rand();
                    pushDot(this.darkSet, x0 * R + gauss(rand) * R * 0.025 * (1.4 - t), -R * 0.2 + t * h * R * 0.4,
                            gauss(rand) * R * 0.025, R * (0.02 + rand() * 0.025), [0, 0, 0]);
                }
            });
        }
        // The young stars that light it.
        const count = Math.max(4, Math.floor(R / 3));
        for (let i = 0; i < count * 6; i++) {
            const s = youngStar(rand, 1);
            this.stars.push({p: [gauss(rand) * R * 0.3, gauss(rand) * R * 0.3, gauss(rand) * R * 0.3], M: s.M, T: s.T});
        }
        for (let i = 0; i < count; i++) {
            this.stars.push({p: [gauss(rand) * R * 0.08, gauss(rand) * R * 0.08, gauss(rand) * R * 0.08],
                             M: -5 - rand() * 2, T: 30000 + rand() * 10000});
        }
        if (this.opt.eta) {
            const eta = glow(this.fade, '#ffd9b0', 2.0, 3.4);
            eta.scale.setScalar(R * 0.05);
            eta.position.set(R * 0.1, 0, 0);
            this.lights.push(eta);
        }
    }

    planetary(R, form) {
        const rand = this.rand;
        const n = Math.floor(5000 * Math.min(1.5, this.k));
        for (let i = 0; i < n; i++) {
            let d = randomDir(rand), r;
            if (form === 'ring') {
                // A thick ring (a short barrel) seen nearly along its axis.
                const a = rand() * Math.PI * 2;
                r = R * (0.55 + 0.35 * Math.abs(gauss(rand)) * 0.6);
                d = [Math.cos(a), gauss(rand) * 0.25, Math.sin(a)];
            } else if (form === 'bipolar') {
                // Two lobes along the axis with a waist of dust.
                const side = rand() < 0.5 ? -1 : 1;
                const t = Math.pow(rand(), 0.6);
                const w = Math.sin(Math.PI * t) * 0.45;
                const a = rand() * Math.PI * 2;
                d = [Math.cos(a) * w, side * t, Math.sin(a) * w];
                r = R * (0.9 + gauss(rand) * 0.06);
            } else {
                r = R * (0.75 + gauss(rand) * 0.12) * (rand() < 0.3 ? 0.55 : 1);
            }
            const x = d[0] * r, y = d[1] * r, z = d[2] * r;
            const out = Math.min(1, Math.hypot(x, y, z) / R);
            // Oxygen inside glows blue-green, hydrogen and nitrogen outside red.
            const c = out < 0.62 ? [0.2, 0.65, 0.75] : out < 0.8 ? [0.55, 0.55, 0.5] : [0.9, 0.22, 0.3];
            pushDot(this.glowSet, x, y, z, R * (0.06 + rand() * 0.1), c.map((v) => v * (0.07 + rand() * 0.12)));
        }
        if (form === 'bipolar') {
            for (let i = 0; i < 700; i++) {
                const a = rand() * Math.PI * 2, r = R * (0.08 + rand() * 0.15);
                pushDot(this.darkSet, Math.cos(a) * r, gauss(rand) * R * 0.03, Math.sin(a) * r, R * 0.05, [0, 0, 0]);
            }
        }
        // The white dwarf in the middle.
        const wd = glow(this.fade, '#dfe8ff', 1.6, 3.6);
        wd.scale.setScalar(R * 0.04);
        this.lights.push(wd);
    }

    remnant(R, crab) {
        const rand = this.rand;
        const n = Math.floor(7000 * Math.min(1.5, this.k));
        if (crab) {
            // The Crab: orange filaments round a blue haze of electrons spun by the pulsar.
            for (let i = 0; i < n; i++) {
                const d = randomDir(rand);
                const filament = rand() < 0.6;
                const r = (filament ? 0.6 + rand() * 0.4 : Math.pow(rand(), 0.5) * 0.8) * R;
                const c = filament ? [0.95, 0.42, 0.18] : [0.3, 0.45, 0.95];
                pushDot(this.glowSet, d[0] * r * 1.3, d[1] * r, d[2] * r, R * (0.04 + rand() * 0.08),
                        c.map((v) => v * (filament ? 0.12 + rand() * 0.2 : 0.04 + rand() * 0.06)));
            }
            const pulsar = glow(this.fade, '#e6eeff', 2.4, 3.8);
            pulsar.scale.setScalar(R * 0.03);
            this.lights.push(pulsar);
            return;
        }
        // A thin shell torn into filaments.
        const strands = 60;
        for (let s = 0; s < strands; s++) {
            const a = randomDir(rand), b = randomDir(rand);
            const ax = new THREE.Vector3(...a), bx = new THREE.Vector3(...b);
            const nrm = new THREE.Vector3().crossVectors(ax, bx).normalize();
            const tan = new THREE.Vector3().crossVectors(nrm, ax).normalize();
            const len = 0.4 + rand() * 1.2;
            const c = rand() < 0.5 ? [0.9, 0.25, 0.3] : [0.25, 0.75, 0.7];
            const per = Math.floor(n / strands);
            for (let i = 0; i < per; i++) {
                const t = (rand() - 0.5) * len;
                const p = ax.clone().multiplyScalar(Math.cos(t)).addScaledVector(tan, Math.sin(t))
                    .multiplyScalar(R * (0.96 + gauss(rand) * 0.02));
                pushDot(this.glowSet, p.x, p.y, p.z, R * (0.008 + rand() * 0.015), c.map((v) => v * (0.3 + rand() * 0.5)));
            }
        }
        // The neutron star left by the explosion.
        const ns = glow(this.fade, '#e6eeff', 1.2, 3.8);
        ns.scale.setScalar(R * 0.01);
        this.lights.push(ns);
    }

    bubble(R) {
        const rand = this.rand;
        const n = Math.floor(5000 * Math.min(1.5, this.k));
        for (let i = 0; i < n; i++) {
            const d = randomDir(rand);
            const shell = rand() < 0.55;
            const r = shell ? R * 0.35 * (0.97 + gauss(rand) * 0.02) : R * (0.4 + rand() * 0.6);
            const c = shell ? [0.35, 0.6, 0.8] : [0.8, 0.22, 0.3];
            pushDot(this.glowSet, d[0] * r + (shell ? 0 : R * 0.3), d[1] * r, d[2] * r, R * (shell ? 0.02 + rand() * 0.03
                : 0.07 + rand() * 0.14), c.map((v) => v * (shell ? 0.2 + rand() * 0.3 : 0.05 + rand() * 0.08)));
        }
        this.stars.push({p: [R * 0.08, 0, 0], M: -6.5, T: 37000});
    }

    dark(R) {
        const rand = this.rand;
        const n = Math.floor(3500 * Math.min(1.5, this.k));
        for (let i = 0; i < n; i++) {
            let x = gauss(rand) * R * 0.4, y = gauss(rand) * R * 0.3, z = gauss(rand) * R * 0.25;
            if (this.opt.horse) {
                // The head and neck of the horse rising from the dark cloud below.
                const t = rand();
                if (t < 0.5) { y = -R * 0.6 + gauss(rand) * R * 0.15; x = gauss(rand) * R * 0.9; }
                else { const u = rand(); x = R * (0.1 * u - 0.05) + gauss(rand) * R * 0.08; y = -R * 0.4 + u * R * 0.7; }
                z = gauss(rand) * R * 0.08;
            }
            pushDot(this.darkSet, x, y, z, R * (0.06 + rand() * 0.08), [0, 0, 0]);
        }
        if (this.opt.horse) {
            // The glowing hydrogen of IC 434 behind it.
            for (let i = 0; i < 3500; i++) {
                pushDot(this.glowSet, gauss(rand) * R * 0.9, gauss(rand) * R * 0.7 + R * 0.3, -R * 0.4 + gauss(rand) * R * 0.05,
                        R * (0.12 + rand() * 0.15), [0.85, 0.2, 0.3].map((v) => v * (0.04 + rand() * 0.07)));
            }
        }
        if (this.opt.reflection) {
            for (let i = 0; i < 1200; i++) {
                pushDot(this.glowSet, gauss(rand) * R * 0.3, gauss(rand) * R * 0.25, gauss(rand) * R * 0.2,
                        R * (0.04 + rand() * 0.05), (rand() < 0.5 ? [0.2, 0.3, 0.7] : [0.7, 0.5, 0.25])
                            .map((v) => v * (0.2 + rand() * 0.3)));
            }
        }
    }

    update(st) {
        const e = this.e;
        this.mats.forEach((m) => { m.uniforms.pixel.value = e.renderer.getPixelRatio(); });
        const f = focal(e);
        this.lights.forEach((l) => {
            const p = l.getWorldPosition(new THREE.Vector3()).sub(this.root.position);
            const d = Math.max(st.cam.distanceTo(p), 1e-9);
            l.userData.base = l.userData.base || l.scale.x;
            l.scale.setScalar(Math.max(l.userData.base, 6 * d / f));
        });
    }
}

// ---------------------------------------------------------------- far galaxies (units: light-years)

class GalaxyKit extends Kit {
    constructor(v, o) {
        super(v, o, LY);
        // The model of stars and dust: it gives way to the photograph when the camera looks from near the Earth.
        this.inner = {value: 0};
        this.discFade = {value: 0};
        const g = o.galaxy;
        this.g = g;
        const tier = core.TIERS[this.e.tier];
        const rand = seeded(o.en);
        const R = g.diameter * 500;          // light-years
        this.R = R;
        const scale = R / 55;                // makeGalaxy draws a disc of about 55 model units in radius
        const turn = discTurn(g.ra, g.dec, g.pa, g.incl);
        this.group = new THREE.Group();
        this.group.matrixAutoUpdate = false;
        this.group.matrix.copy(turn);
        this.toDisc = turn.clone().invert();
        this.root.add(this.group);
        const count = Math.floor(tier.local * 0.9);
        const kinds = {grand: 'milky', barred: 'milky', andromeda: 'andromeda', flocculent: 'flocculent',
                       sombrero: 'andromeda', starburst: 'flocculent'};
        const m1 = particleMaterial(this.inner, {maxSize: 30}), m2 = particleMaterial(this.inner, {dark: true, maxSize: 30});
        this.mats.push(m1, m2);
        if (kinds[g.kind]) {
            const kind = kinds[g.kind];
            const gal = makeGalaxy(kind, count, scale, o.en.length * 131);
            const disc = galaxyDisc(kind, this.discFade, scale);
            this.disc = disc;
            if (g.kind === 'barred') disc.uniforms.bar.value = 1.4;
            if (g.kind === 'sombrero') disc.uniforms.armWeight.value = 0.15;
            this.group.add(disc.mesh, particles(gal.stars, m1), particles(gal.dust, m2));
            if (g.kind === 'sombrero') {
                // A huge bulge and the ring of dust seen almost edge-on.
                const bulge = dotSet(), ring = dotSet();
                for (let i = 0; i < count * 0.4; i++) {
                    const r = Math.abs(gauss(rand)) * R * 0.28, d = randomDir(rand);
                    pushDot(bulge, d[0] * r, d[2] * r, d[1] * r * 0.75, R * (0.012 + rand() * 0.012),
                            [1.0, 0.8, 0.55].map((c) => c * 0.22));
                }
                for (let i = 0; i < count * 0.25; i++) {
                    const r = R * (0.62 + gauss(rand) * 0.05), a = rand() * Math.PI * 2;
                    pushDot(ring, Math.cos(a) * r, Math.sin(a) * r, gauss(rand) * R * 0.01, R * 0.025, [0, 0, 0]);
                }
                this.group.add(particles(bulge, m1), particles(ring, m2));
            }
            if (g.kind === 'starburst') {
                // The wind of hot gas blown out of the middle of the Cigar Galaxy.
                const wind = dotSet();
                for (let i = 0; i < count * 0.3; i++) {
                    const side = rand() < 0.5 ? -1 : 1, t = Math.pow(rand(), 0.7);
                    const w = R * (0.05 + 0.25 * t);
                    pushDot(wind, gauss(rand) * w, gauss(rand) * w, side * t * R * 0.7, R * (0.01 + rand() * 0.02),
                            [0.95, 0.25, 0.3].map((c) => c * (0.2 + rand() * 0.3)));
                }
                this.group.add(particles(wind, m1));
            }
        } else {
            // An elliptical galaxy: a smooth swarm of old stars denser to the middle (de Vaucouleurs-like).
            const set = dotSet();
            const flat = g.kind === 'cena' ? 0.8 : 0.92;
            for (let i = 0; i < count; i++) {
                const r = R * 0.12 * Math.pow(-Math.log(1 - rand() * 0.999), 2.2) * 0.5;
                if (r > R) { i--; continue; }
                const d = randomDir(rand);
                pushDot(set, d[0] * r, d[1] * r, d[2] * r * flat, R * (0.006 + rand() * 0.012),
                        [1.0, 0.82, 0.6].map((c) => c * 0.2));
            }
            this.group.add(particles(set, m1));
            const halo = glow(this.inner, '#ffdcb0', 0.35, 2.4);
            halo.scale.setScalar(R * 0.6);
            // Drawn first: the dust of Centaurus A darkens it.
            halo.renderOrder = -2;
            this.halo = halo;
            this.root.add(halo);
            if (g.kind === 'cena') {
                // The lane of dust across Centaurus A: the remains of a swallowed spiral.
                const lane = dotSet(), young = dotSet();
                for (let i = 0; i < count * 0.4; i++) {
                    const a = rand() * Math.PI * 2, r = R * (0.05 + Math.pow(rand(), 0.8) * 0.3);
                    const warp = Math.sin(a * 2) * r * 0.15;
                    pushDot(lane, Math.cos(a) * r, Math.sin(a) * r * 0.25 + warp, gauss(rand) * R * 0.01,
                            R * (0.015 + rand() * 0.015), [0, 0, 0]);
                    if (rand() < 0.25) pushDot(young, Math.cos(a) * r, Math.sin(a) * r * 0.25 + warp, gauss(rand) * R * 0.01,
                                               R * 0.01, [0.9, 0.3, 0.45].map((c) => c * 0.4));
                }
                this.group.add(particles(lane, m2), particles(young, m1));
            }
        }
        if (g.hole) {
            const spec = HOLES[g.hole];
            const axis = skyDirection(spec.ra, spec.dec, spec.axis[0], spec.axis[1]);
            this.hole = new Hole(this, spec, axis);
            // The jet: a narrow beam of electrons near the speed of light, thousands of light-years long.
            const jet = dotSet();
            const len = g.hole === 'm87' ? 5000 : 15000;
            for (let i = 0; i < 2600; i++) {
                const t = Math.pow(rand(), 1.4);
                const w = 2 + t * len * 0.04;
                const side = g.hole === 'cena' && rand() < 0.4 ? -1 : 1;
                pushDot(jet, gauss(rand) * w, side * t * len, gauss(rand) * w, w * 0.6 + 1,
                        [0.45, 0.6, 1.0].map((c) => c * (0.25 + 0.4 * (1 - t))));
            }
            const beam = new THREE.Group();
            beam.matrixAutoUpdate = false;
            beam.matrix.copy(frameAlong(axis));
            beam.add(particles(jet, m1));
            this.root.add(beam);
            // Stars round the black hole in the middle.
            this.swarmMat = swarmMaterial(1 / 3.26156, this.fade);
            this.mats.push(this.swarmMat);
            const list = [];
            for (let i = 0; i < Math.floor(tier.stars * 0.3); i++) {
                const r = 40 * Math.pow(rand(), 1 / 1.2) + 0.05;
                const d = randomDir(rand);
                const s = oldStar(rand);
                list.push({p: [d[0] * r, d[1] * r, d[2] * r], M: s.M, T: s.T});
            }
            this.root.add(swarm(list, this.swarmMat));
        }
        this.starsInside(rand, tier, !!kinds[g.kind], g.kind === 'cena' ? 0.8 : 0.92);
        if (PHOTOS[o.en]) this.photograph(PHOTOS[o.en]);
    }

    /** Stars one by one, of the bulge and the disc: from inside the galaxy its particles are only a haze. */
    starsInside(rand, tier, spiral, flat) {
        const R = this.R, n = Math.floor(tier.stars * 1.0);
        const ball = [], plane = [];
        for (let i = 0; i < n; i++) {
            if (!spiral || rand() < 0.4) {
                const r = R * (spiral ? 0.12 : 0.3) * Math.pow(rand(), 1.8) + R * 0.002;
                const d = randomDir(rand), s = oldStar(rand);
                const p = [d[0] * r, d[1] * r, d[2] * r * (spiral ? 0.6 : flat)];
                (spiral ? plane : ball).push({p: p, M: s.M - 0.6, T: s.T});
            } else {
                const r = R * (0.05 + 0.9 * Math.pow(rand(), 0.7)), a = rand() * Math.PI * 2;
                const s = rand() < 0.3 ? youngStar(rand, 1) : oldStar(rand);
                plane.push({p: [Math.cos(a) * r, Math.sin(a) * r, gauss(rand) * R * 0.01], M: s.M, T: s.T});
            }
        }
        // Each point stands for a crowd of stars: they show to a fainter limit than the eye's.
        const mat = swarmMaterial(1 / 3.26156, this.inner);
        mat.uniforms.limit.value = 11.5;
        mat.uniforms.gain.value = 1.1;
        this.mats.push(mat);
        if (ball.length) this.root.add(swarm(ball, mat));
        if (plane.length) this.group.add(swarm(plane, mat));
    }

    /** The Hubble photograph on the plane of the sky, facing the Earth, its major axis along the model's. */
    photograph([name, w, h]) {
        const g = this.g;
        const ph = makePhoto(this.e, name, g.ra, g.dec, g.pa);
        this.photoTex = ph.tex;
        this.toEarth = ph.toEarth;
        this.photoUniforms = ph.uniforms;
        ph.place(new THREE.Vector3(), this.R * 2, w, h);
        this.photo = ph.mesh;
        this.root.add(ph.mesh);
    }

    range() { return [this.R * 40 * LY, this.R * 120 * LY]; }

    update(st) {
        const e = this.e;
        this.mats.forEach((m) => { m.uniforms.pixel.value = e.renderer.getPixelRatio(); });
        let k = 0;
        // Whole from near the line of sight of the Earth and from afar; the model takes over close in or aside.
        if (this.photo && this.photoTex.userData.loaded) k = photoShare(st.cam, this.toEarth, this.R);
        if (this.photo) this.photoUniforms.intensity.value = this.fade.value * k;
        this.inner.value = this.fade.value * (1 - k);
        const d = st.cam.length();
        this.veil = 1 - core.smooth(this.R * 0.3, this.R * 1.5, d);
        // Inside the galaxy its particles stay specks of light, not blots across the screen.
        const near = core.smooth(this.R * 0.05, this.R * 0.8, d);
        this.mats.forEach((m) => { if (m.uniforms.maxSize) m.uniforms.maxSize.value = 2 + 28 * near; });
        if (this.disc) {
            // The smooth light of the disc is seen from outside it, not from within its plane.
            const local = st.cam.clone().applyMatrix4(this.toDisc);
            // From within the galaxy its stars draw it; the sheet would burn white over the sky.
            this.discFade.value = this.inner.value * core.smooth(this.R * 0.02, this.R * 0.15,
                                                                 Math.abs(local.z) + Math.max(0, d - this.R)) *
                core.smooth(this.R * 0.5, this.R * 1.2, d);
        }
        if (this.halo) {
            // The smooth light of the middle goes when the camera is inside it.
            this.halo.material.uniforms.intensity.value = 0.35 * core.smooth(this.R * 0.6, this.R * 1.6, st.cam.length());
        }
        if (this.hole) this.hole.update(st.cam, st);
    }

    draw(renderer, camera) { if (this.hole) this.hole.draw(renderer, camera); }

    dispose() {
        super.dispose();
        if (this.hole) this.hole.dispose();
    }
}

/** The plane of a galaxy seen at (ra, dec) with the position angle and inclination → scene matrix (x major axis,
 * y in the plane, z the axis), as for the discs of the Local Group. */
export function discTurn(ra, dec, pa, incl) {
    const {los, major, minor} = skyAxes(ra, dec, pa);
    const I = incl * Math.PI / 180;
    const normal = los.clone().multiplyScalar(-Math.cos(I)).addScaledVector(minor, Math.sin(I)).normalize();
    const y = new THREE.Vector3().crossVectors(normal, major).normalize();
    const s = (v) => scene([v.x, v.y, v.z]);
    return new THREE.Matrix4().makeBasis(s(major), s(y), s(normal));
}

/** A photograph of a galaxy on the plane of the sky at (ra, dec), facing the Earth, its major axis at the position
 * angle pa (the photograph is turned with that axis level). place(centre, diameter, w, h) sets its size, w and h in
 * diameters of the galaxy. */
export function makePhoto(e, name, ra, dec, pa) {
    const tex = e.texture(name, '#000000');
    tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
    const sky = skyAxes(ra, dec, pa);
    const s = (vec) => scene([vec.x, vec.y, vec.z]);
    const right = s(sky.major).negate(), up = s(sky.minor), toEarth = s(sky.los).negate();
    const uniforms = {map: {value: tex}, intensity: {value: 0}};
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({
        vertexShader: PHOTO.vertex, fragmentShader: PHOTO.fragment, uniforms: uniforms,
        transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
    }));
    mesh.matrixAutoUpdate = false;
    mesh.frustumCulled = false;
    const place = (centre, D, w, h) => {
        mesh.matrix.makeBasis(right.clone().multiplyScalar(w * D), up.clone().multiplyScalar(h * D), toEarth.clone())
            .setPosition(centre);
        mesh.matrixWorldNeedsUpdate = true;
    };
    return {mesh: mesh, uniforms: uniforms, tex: tex, toEarth: toEarth, place: place};
}

/** How much a photograph shows: whole seen from near the line of sight of the Earth and from afar (cam: the camera
 * from the galaxy's middle, R its radius in the same units). */
export function photoShare(cam, toEarth, R) {
    const d = cam.length();
    const along = d > 0 ? cam.dot(toEarth) / d : 1;
    return core.smooth(0.707, 0.906, along) * core.smooth(R * 0.9, R * 2.2, d);
}

/** Equatorial axes of a galaxy on the sky: the line of sight, the major axis at position angle pa and the minor. */
function skyAxes(ra, dec, pa) {
    const los = new THREE.Vector3(...radec(ra, dec, 1)).normalize();
    const z = new THREE.Vector3(0, 0, 1);
    const north = z.clone().addScaledVector(los, -z.dot(los)).normalize();
    const east = new THREE.Vector3().crossVectors(z, los).normalize();
    const P = pa * Math.PI / 180;
    const major = north.clone().multiplyScalar(Math.cos(P)).addScaledVector(east, Math.sin(P));
    const minor = new THREE.Vector3().crossVectors(los, major).normalize();
    return {los: los, major: major, minor: minor};
}

// ---------------------------------------------------------------- the choice of a close view

/** The kind of close view an object has, or null. */
export function kitKind(o) {
    if (!o) return null;
    if (o.level === 3 && o.kind === 'star' && o.id !== 'sun-star') return 'star';
    if (o.id === 'sgr-a' || o.id === 'milky-way') return 'nucleus';
    if (o.id === 'lg:Andromeda Galaxy') return 'nucleus';
    if (o.en === 'Cygnus X-1') return 'xray';
    if (o.level === 4 && DEEP[o.en]) return 'deep';
    if (o.level === 6 && o.galaxy) return 'galaxy';
    return null;
}

/** The size (light-years) of a nebula or a cluster, for the distance the camera flies to; 0 when unknown. */
export function deepSize(en) { return DEEP[en] ? DEEP[en][0] : 0; }

function makeKit(v, o) {
    switch (kitKind(o)) {
    case 'star': return new StarKit(v, o);
    case 'nucleus': return new NucleusKit(v, o, o.id === 'lg:Andromeda Galaxy' ? 'm31' : 'sgr');
    case 'xray': return new XrayKit(v, o);
    case 'deep': return new DeepKit(v, o, DEEP[o.en]);
    case 'galaxy': return new GalaxyKit(v, o);
    default: return null;
    }
}

export class Vicinity {
    constructor(engine) {
        this.engine = engine;
        this.scene = new THREE.Scene();
        this.kits = new Map();
        this.kit = null;
        this.cam = new THREE.Vector3();
        this.dist = Infinity;
        this.labels = [];
        this.lastT = null;
        this.lastTime = null;
    }

    /** The object the camera is at or flies to. */
    target() {
        const e = this.engine;
        if (e.theatre) return null;
        if (e.flight) return e.flight.object;
        return e.focus && e.focus.object ? e.focus.object : null;
    }

    /** Whether the level of the focus keeps being drawn below its band (the camera is inside one of its objects). */
    holds(level) {
        const o = this.target();
        return !!o && o.level === level && (!!kitKind(o) || o.kind === 'galaxy');
    }

    kitFor(o) {
        let kit = this.kits.get(o.id);
        if (!kit) {
            kit = makeKit(this, o);
            if (!kit) return null;
            this.kits.set(o.id, kit);
            this.scene.add(kit.root);
            // Keep the last few close views; free the others.
            if (this.kits.size > 4) {
                for (const [id, k] of this.kits) {
                    if (k === kit || k === this.kit) continue;
                    this.scene.remove(k.root);
                    k.disposed = true;
                    k.dispose();
                    this.kits.delete(id);
                    break;
                }
            }
        }
        return kit;
    }

    /** Every frame, after the camera has turned: which close view, how much of it, and where the camera is in it. */
    update(time) {
        const e = this.engine;
        const o = this.target();
        this.labels = [];
        this.blockers = [];
        this.glare = 0;
        this.veil = 0;
        this.hide = null;
        const kit = o && kitKind(o) ? this.kitFor(o) : null;
        this.kits.forEach((k) => { k.root.visible = false; });
        this.kit = kit;
        const dt = this.lastTime === null ? 0 : Math.min(0.1, Math.max(0, time - this.lastTime));
        const simDt = this.lastT === null ? 0 : (e.t - this.lastT) / 1000;
        this.lastTime = time;
        this.lastT = e.t;
        if (!kit) return false;
        const L = o.level;
        const cam = e.cameraIn(L, new THREE.Vector3());
        const at = o.pos(new THREE.Vector3());
        // Metres from the object, in double precision before any 32-bit buffer sees it.
        const rel = cam.sub(at).multiplyScalar(core.UNIT[L]);
        this.dist = rel.length();
        const [whole, gone] = kit.range();
        kit.fade.value = 1 - core.smooth(Math.log10(whole), Math.log10(gone), Math.log10(Math.max(this.dist, 1)));
        if (kit.fade.value <= 0.002) return false;
        kit.root.visible = true;
        this.cam.copy(rel).multiplyScalar(1 / kit.unit);
        kit.root.position.copy(this.cam).negate();
        kit.animate = false;
        kit.glare = 0;
        kit.update({cam: this.cam, dist: this.dist, t: e.t, time: time, dt: dt, simDt: simDt});
        kit.root.updateMatrixWorld(true);
        const h = kit.hidden();
        if (h && L === 3) this.hide = {pos: at, r: h.r, k: kit.fade.value};
        this.glare = kit.glare * kit.fade.value;
        this.veil = (kit.veil || 0) * kit.fade.value;
        this.blockers = kit.blockers.map((b) => ({pos: b.pos.clone().sub(this.cam), r: b.r, unit: kit.unit}));
        kit.labels.forEach((l) => {
            const v = l.pos.clone().sub(this.cam);
            if (!this.blocks(v, v.length() * kit.unit)) this.labels.push({pos: v, text: l.text, off: l.off || 0});
        });
        return !!kit.animate;
    }

    /** Whether a point (seen along v from the camera, `metres` away) is behind a sphere of the close view. */
    blocks(v, metres) {
        for (const b of this.blockers || []) {
            const d = b.pos.length();
            if ((d + b.r) * b.unit * 1.0001 >= metres) continue;
            const along = v.clone().normalize();
            const angle = along.angleTo(b.pos);
            if (angle < Math.asin(Math.min(1, b.r / Math.max(d, b.r * 1.0001)))) return true;
        }
        return false;
    }

    /** Fade of the close view of an object (for the level that draws its far mark). */
    fadeOf(o) {
        const k = this.kit;
        return k && k.o === o && k.root.visible ? k.fade.value : 0;
    }

    draw(renderer, camera) {
        const kit = this.kit;
        if (!kit || !kit.root.visible) return;
        const D = Math.max(this.cam.length(), 1e-12);
        camera.near = D * 1e-4;
        camera.far = D * 1e8;
        camera.updateProjectionMatrix();
        renderer.clearDepth();
        renderer.render(this.scene, camera);
        if (kit.draw) kit.draw(renderer, camera);
    }
}
