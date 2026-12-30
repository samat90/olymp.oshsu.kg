/* «Код Вселенной», scenario: the future of the Sun. Units: astronomical units; time: the Sun's age in billions of
 * years.
 *
 * The track of a star of one solar mass after the models of Sackmann, Boothroyd & Kraemer (1993) and Schröder & Smith
 * (2008). On the main sequence the core turns hydrogen into helium, its mean particle mass grows and it contracts and
 * heats: the luminosity grows by about 10 % per billion years, and in about a billion years the Earth loses its oceans.
 * At 10.9 billion years the core runs out of hydrogen; the shell around it burns on, the envelope swells and cools
 * (subgiant, then the red-giant branch). At the tip, 12.17 billion years, the Sun is about 250 times its radius and
 * 2700 times as bright, at 2600–3000 K; its wind (Reimers: ṁ ∝ L·R/M) has carried away a third of its mass. A planet's
 * orbit widens as the mass falls (the angular momentum L = m·√(G·M·a) is kept, so a ∝ 1/M). Mercury and Venus are
 * swallowed; the Earth's orbit would widen to 1.5 au, but the tides raised on the giant drag it in (Schröder & Smith),
 * so it is most likely swallowed too — the result depends on the poorly known mass loss.
 * Then the helium flash in the degenerate core (invisible from outside), about 100 million years on the horizontal
 * branch (~10 R☉), the asymptotic giant branch with thermal pulses and a superwind, the planetary nebula lit by the
 * bare hot core (O III teal inside, Hα and N II red at the rim, as in the Ring and the Helix), and a white dwarf of
 * 0.54 M☉ the size of the Earth that cools from 100 000 K for billions of years (Mestel cooling).
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {glow, line} from '../level.js';
import {random, gauss, byTier, stageAt, smooth, keyed} from '../theatre.js';

const AU = 1.495978707e11;
const RSUN_AU = 0.00465047;
const REARTH_AU = 6371 / 1.495978707e8;

// ------------------------------------------------------------------------------------------- shared helpers

/** Blackbody colour of temperature T (kelvin) as linear RGB with the largest component 1. */
export function blackbody(T, out) {
    const t = Math.max(1000, Math.min(40000, T)) / 100;
    let r, g, b;
    if (t <= 66) {
        r = 255;
        g = 99.4708025861 * Math.log(t) - 161.1195681661;
        b = t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
    } else {
        r = 329.698727446 * Math.pow(t - 60, -0.1332047592);
        g = 288.1221695283 * Math.pow(t - 60, -0.0755148492);
        b = 255;
    }
    const c = out || new THREE.Color();
    c.setRGB(Math.max(0, Math.min(255, r)) / 255, Math.max(0, Math.min(255, g)) / 255,
             Math.max(0, Math.min(255, b)) / 255, THREE.SRGBColorSpace);
    const m = Math.max(c.r, c.g, c.b, 1e-6);
    return c.setRGB(c.r / m, c.g / m, c.b / m);
}

/** Monotone cubic interpolation through [[x, y], …] (Fritsch–Carlson): smooth, no overshoot, keeps the order. */
export function curve(keys) {
    const n = keys.length, xs = keys.map((k) => k[0]), ys = keys.map((k) => k[1]);
    const d = [], m = new Array(n).fill(0);
    for (let i = 0; i < n - 1; i++) d.push((ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]));
    m[0] = d[0];
    m[n - 1] = d[n - 2];
    for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2;
    for (let i = 0; i < n - 1; i++) {
        if (d[i] === 0) { m[i] = 0; m[i + 1] = 0; continue; }
        const a = m[i] / d[i], b = m[i + 1] / d[i], s = a * a + b * b;
        if (s > 9) {
            const tau = 3 / Math.sqrt(s);
            m[i] = tau * a * d[i];
            m[i + 1] = tau * b * d[i];
        }
    }
    return function (x) {
        if (x <= xs[0]) return ys[0];
        if (x >= xs[n - 1]) return ys[n - 1];
        let i = 0;
        while (x > xs[i + 1]) i++;
        const h = xs[i + 1] - xs[i], u = (x - xs[i]) / h;
        const h00 = 2 * u * u * u - 3 * u * u + 1, h10 = u * u * u - 2 * u * u + u;
        const h01 = -2 * u * u * u + 3 * u * u, h11 = u * u * u - u * u;
        return h00 * ys[i] + h10 * h * m[i] + h01 * ys[i + 1] + h11 * h * m[i + 1];
    };
}

/** The Milky Way panorama around the scene, at a distance that follows the camera (direction only). */
export function skyDome(th, gain) {
    const radius = {value: 1};
    const m = new THREE.ShaderMaterial({
        vertexShader: /* glsl */`
uniform float radius;
varying vec3 vDir;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vDir = position;
    vec3 v = mat3(viewMatrix) * (mat3(modelMatrix) * position) * radius;
    gl_Position = projectionMatrix * vec4(v, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
        fragmentShader: /* glsl */`
uniform sampler2D map;
uniform float gain;
varying vec3 vDir;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec3 d = normalize(vDir);
    vec2 uv = vec2(fract(0.5 - cz_atan(d.z, d.x) / 6.2831853), 0.5 + asin(clamp(d.y, -1.0, 1.0)) / 3.14159265);
    gl_FragColor = vec4(texture2D(map, uv).rgb * gain, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`,
        uniforms: {radius: radius, gain: {value: gain}, map: {value: th.texture('sky', '#000000')}},
        depthWrite: false, depthTest: false, side: THREE.BackSide
    });
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 24), m);
    mesh.frustumCulled = false;
    mesh.renderOrder = -10;
    mesh.userData.radius = radius;
    return mesh;
}

/** A planet with a map, lit by a star at `light` (world position): diffuse, a dim night side, glow of heat. */
export function planetMaterial(th, name, fallback) {
    return new THREE.ShaderMaterial({
        vertexShader: /* glsl */`
varying vec2 vUv;
varying vec3 vNormalW;
varying vec3 vPosW;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    vec4 w = modelMatrix * vec4(position, 1.0);
    vPosW = w.xyz;
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
        fragmentShader: /* glsl */`
uniform sampler2D map;
uniform vec3 light;
uniform vec3 lightColor;
uniform float ambient;
uniform float dry;
uniform float heat;
uniform float fade;
varying vec2 vUv;
varying vec3 vNormalW;
varying vec3 vPosW;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    vec3 toL = light - vPosW;
    vec3 L = toL / max(length(toL), 1e-12);
    float ndl = dot(N, L);
    vec3 base = texture2D(map, vUv).rgb;
    // A dried-out world: the blue of the seas goes, the land turns to rock and sand.
    float grey = dot(base, vec3(0.3, 0.55, 0.15));
    base = mix(base, vec3(grey) * vec3(1.25, 0.95, 0.7), dry);
    float diffuse = max(ndl, 0.0);
    vec3 color = base * (ambient + 1.5 * diffuse * lightColor);
    // Close to a giant the day side melts and glows.
    color += vec3(1.0, 0.32, 0.06) * heat * (0.35 + 0.65 * smoothstep(-0.2, 0.6, ndl));
    gl_FragColor = vec4(color * fade, fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`,
        uniforms: {
            map: {value: th.texture(name, fallback || '#888888')}, light: {value: new THREE.Vector3()},
            lightColor: {value: new THREE.Color(1, 1, 1)}, ambient: {value: 0.03}, dry: {value: 0}, heat: {value: 0},
            fade: {value: 1}
        }
    });
}

/**
 * A star: convection cells that boil (granulation; the cells grow as the surface gravity falls, so a red giant has
 * only a few huge ones), darker limb, colour from the temperature. hot/cool are the colours of the cells and lanes.
 */
export function starMaterial(th) {
    const hq = th.tier === 'low' ? 0 : 1;
    return new THREE.ShaderMaterial({
        defines: {HQ: hq},
        vertexShader: /* glsl */`
varying vec3 vNormalV;
varying vec3 vPosV;
varying vec3 vLocal;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vLocal = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPosV = mv.xyz;
    vNormalV = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
        fragmentShader: /* glsl */`
uniform vec3 hot;
uniform vec3 cool;
uniform float cells;
uniform float conv;
uniform float flow;
uniform float gain;
uniform float limbK;
varying vec3 vNormalV;
varying vec3 vPosV;
varying vec3 vLocal;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 V = -vPosV / max(length(vPosV), 1e-12);
    float mu = clamp(dot(normalize(vNormalV), V), 0.0, 1.0);
    float limb = 1.0 - limbK * (1.0 - mu) - 0.12 * (1.0 - mu * mu);
    vec3 q = vLocal * cells + vec3(flow, -0.7 * flow, 0.4 * flow);
    float n = cz_noise(q) + 0.5 * cz_noise(q * 2.13 + 3.1);
#if HQ == 1
    n += 0.25 * cz_noise(q * 4.31 - 1.7);
#endif
    float gran = smoothstep(-0.32, 0.42, n);
    float big = cz_noise(vLocal * max(cells * 0.22, 1.2) + vec3(0.3 * flow));
    float k = mix(0.72, gran, conv);
    vec3 color = mix(cool, hot, k) * (1.0 + 0.22 * big * conv);
    color = mix(color, cool * 0.8, (1.0 - mu) * 0.45);
    gl_FragColor = vec4(color * max(limb, 0.0) * gain, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`,
        uniforms: {
            hot: {value: new THREE.Color(1, 0.9, 0.7)}, cool: {value: new THREE.Color(1, 0.5, 0.2)},
            cells: {value: 30}, conv: {value: 1}, flow: {value: 0}, gain: {value: 1.8}, limbK: {value: 0.55}
        }
    });
}

/** A cheap 3D value noise in [0, 1] for placing particles (seeded by the lattice). */
export function noise3(x, y, z) {
    const h = (i, j, k) => {
        let n = Math.imul(i, 374761393) + Math.imul(j, 668265263) + Math.imul(k, 2147483647);
        n = Math.imul(n ^ (n >>> 13), 1274126177);
        return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
    };
    const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z);
    const xf = x - xi, yf = y - yi, zf = z - zi;
    const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf), w = zf * zf * (3 - 2 * zf);
    const l = (a, b, t) => a + (b - a) * t;
    return l(l(l(h(xi, yi, zi), h(xi + 1, yi, zi), u), l(h(xi, yi + 1, zi), h(xi + 1, yi + 1, zi), u), v),
             l(l(h(xi, yi, zi + 1), h(xi + 1, yi, zi + 1), u), l(h(xi, yi + 1, zi + 1), h(xi + 1, yi + 1, zi + 1), u),
               v), w);
}

export function fbm3(x, y, z) {
    return 0.5 * noise3(x, y, z) + 0.3 * noise3(x * 2.1 + 5, y * 2.1, z * 2.1) +
        0.2 * noise3(x * 4.3, y * 4.3 + 3, z * 4.3);
}

/** On a tall screen (a phone held upright) the view is narrow: step back so the same width fits. */
export function portrait(th) {
    const e = th.engine, aspect = e.width / Math.max(1, e.height);
    return aspect < 0.9 ? Math.log10(Math.min(2.2, 0.9 / aspect)) : 0;
}

// ------------------------------------------------------------------------------------------- the model

// Keyframes in playback seconds: the age (billions of years), log10 of the radius (R☉), log10 of the temperature (K),
// the mass (M☉). The long main sequence goes fast, the giant phases slowly.
const KEYS = [
    // p      age          R       T       M
    [0, 4.600, 1.00, 5772, 1.000],
    [2.5, 4.625, 1.00, 5772, 1.000],
    [6.5, 5.700, 1.07, 5800, 1.000],
    [12, 10.90, 1.58, 5740, 1.000],      // the core runs out of hydrogen
    [17, 11.60, 2.30, 4900, 0.999],      // subgiant
    [21, 11.95, 6.00, 4500, 0.995],      // red-giant branch
    [25, 12.10, 25.0, 4100, 0.970],
    [28, 12.150, 90.0, 3600, 0.880],
    [30, 12.163, 170, 3200, 0.780],
    [31.5, 12.167, 250, 2950, 0.670],    // the tip: the helium flash
    [32.6, 12.1671, 235, 3000, 0.670],
    [35, 12.169, 11.0, 4700, 0.670],     // horizontal branch
    [39, 12.270, 10.0, 4800, 0.665],
    [42, 12.283, 40.0, 3800, 0.660],     // asymptotic giant branch
    [44, 12.2895, 150, 3100, 0.630],
    [47.2, 12.2905, 205, 2900, 0.560],   // thermal pulses, the superwind
    [49, 12.29051, 2.6, 30000, 0.545],   // the envelope is gone: the core heats up
    [51, 12.29052, 0.24, 100000, 0.545],
    [57, 12.29060, 0.02, 110000, 0.540],
    [62, 12.2915, 0.013, 80000, 0.540],  // a white dwarf
    [66, 12.39, 0.0125, 20000, 0.540],
    [72, 22.30, 0.0125, 4000, 0.540]
];
const P_TIP = 31.5;
const ageAt = curve(KEYS.map((k) => [k[0], k[1]]));
const logRAt = curve(KEYS.map((k) => [k[0], Math.log10(k[2])]));
const logTAt = curve(KEYS.map((k) => [k[0], Math.log10(k[3])]));
const massAt = curve(KEYS.map((k) => [k[0], k[4]]));
// Radius of the nebula (log10 au): the superwind leaves the star, then the shell flies at ~20 km/s.
const logNebAt = curve([[43, -0.1], [47.2, 0.42], [49, 2.3], [51, 3.4], [55, 4.45], [57, 4.65], [62, 4.95], [72, 5.3]]);
// The camera (log10 of the distance in au).
const LOG = [[0, -1.62], [2.2, -1.62], [6.5, 0.56], [17, 0.6], [27, 0.7], [31.5, 0.76], [35, 0.66], [39.5, 0.66],
             [44, 0.8], [47.6, 0.86], [56.8, 5.3], [59.6, -3.34], [72, -3.05]];
const STARTS = [0, 4, 12.3, 27, 32.2, 39.5, 47.8, 57.2];

const PLANETS = [
    {name: 'mercury', ru: 'Меркурий', ky: 'Меркурий', a: 0.387, size: 0.72, fallback: '#8a8580', phase: 0.6},
    {name: 'venus', ru: 'Венера', ky: 'Венера', a: 0.723, size: 0.95, fallback: '#d9b77a', phase: 2.4},
    {name: 'earth_day', ru: 'Земля', ky: 'Жер', a: 1.0, size: 1.0, fallback: '#3a6db0', phase: 4.1, earth: true},
    {name: 'mars', ru: 'Марс', ky: 'Марс', a: 1.524, size: 0.8, fallback: '#b5643c', phase: 5.3}
];
const ORBIT_COLORS = ['#9a948c', '#e0c27e', '#6aa8ff', '#e07a4a'];

export const stages = [
    {ru: 'Солнцу 4,6 млрд лет — это середина его жизни. В ядре водород превращается в гелий, и Солнце медленно ' +
         'становится ярче: на 10% за миллиард лет.',
     ky: 'Күндүн жашы 4,6 млрд жыл — бул анын өмүрүнүн ортосу. Өзөгүндө суутек гелийге айланат, ошондуктан Күн ' +
         'акырындап жарыгыраак болот: ар бир миллиард жылда 10% га.'},
    {ru: 'Через 1 млрд лет Солнце станет ярче на 10%. Океаны Земли испарятся, и жизнь на поверхности станет ' +
         'невозможной.',
     ky: '1 млрд жылдан кийин Күн 10% га жарыгыраак болот. Жердин океандары бууланып кетет, жер бетинде жашоо ' +
         'мүмкүн болбой калат.'},
    {ru: 'Через 6,3 млрд лет водород в ядре закончится. Солнце начнёт раздуваться, а его поверхность остынет — ' +
         'оно станет красным гигантом.',
     ky: '6,3 млрд жылдан кийин өзөктөгү суутек түгөнөт. Күн шишип чоңоё баштайт, бети муздайт — ал кызыл гигант ' +
         'болуп калат.'},
    {ru: 'Солнце вырастет до ~250 своих радиусов и потеряет треть массы — орбиты планет расширятся. Меркурий и ' +
         'Венера сгорят; Земля, скорее всего, тоже, но это не точно.',
     ky: 'Күн азыркыдан ~250 эсе чоңоюп, массасынын үчтөн бирин жоготот — планеталардын орбиталары кеңейет. ' +
         'Меркурий менен Венера күйүп кетет; Жер да күйүшү ыктымал, бирок бул так эмес.'},
    {ru: 'В ядре за минуты загорается гелий — гелиевая вспышка. Снаружи её не видно: Солнце сжимается до ~10 ' +
         'радиусов и 100 млн лет спокойно сжигает гелий.',
     ky: 'Өзөктө бир нече мүнөттө гелий тутанат — гелий жарылуусу. Ал сырттан көрүнбөйт: Күн ~10 радиуска чейин ' +
         'кичирейип, 100 млн жыл бою гелийди тынч күйгүзөт.'},
    {ru: 'Гелий в ядре кончается. Солнце снова раздувается, пульсирует и сильным ветром сбрасывает внешние слои ' +
         'в космос.',
     ky: 'Өзөктөгү гелий түгөнөт. Күн кайра чоңоюп, термелип турат жана күчтүү шамал менен сырткы катмарларын ' +
         'космоско ыргытат.'},
    {ru: 'Горячее ядро освещает сброшенный газ — светится планетарная туманность: кислород сине-зелёным, водород ' +
         'и азот красным. За десятки тысяч лет она рассеется.',
     ky: 'Ысык өзөк ыргытылган газды жарытат — планетардык тумандуулук жаркырайт: кычкылтек көк-жашыл, суутек ' +
         'менен азот кызыл түстө. Ал он миңдеген жылда таркап кетет.'},
    {ru: 'Остаётся белый карлик — шар из углерода и кислорода массой 0,54 Солнца и размером с Землю. Миллиарды ' +
         'лет он остывает и тускнеет.',
     ky: 'Ак эргежээл калат — массасы Күндүн 0,54 үлүшүндөй, көлөмү Жердей, көмүртек менен кычкылтектен турган ' +
         'шар. Ал миллиарддаган жыл бою муздап, күңүрттөнөт.'}
];

export const note = {
    ru: 'Модель по расчётам эволюции звёзд (Sackmann и др. 1993; Schröder, Smith 2008). Планеты увеличены, их ' +
        'движение показано условно.',
    ky: 'Жылдыздардын эволюциясынын эсептери боюнча модель (Sackmann ж.б. 1993; Schröder, Smith 2008). Планеталар ' +
        'чоңойтулган, алардын кыймылы шарттуу көрсөтүлгөн.'
};

/** The planetary nebula: soft additive points on a homologous expanding shell (v ∝ r keeps its shape). */
const NEBULA = {
    vertex: /* glsl */`
attribute vec4 seed;
uniform float radius;
uniform float ion;
uniform float dust;
uniform float grain;
uniform float pixel;
uniform float gain;
uniform float maxSize;
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    float f = length(position);
    vec4 mv = modelViewMatrix * vec4(position * radius, 1.0);
    float d = max(-mv.z, 1e-9);
    float px = radius * seed.x * grain * pixel / d;
    // A grain far bigger than the limit is the camera flying through the gas: drop it (the smooth light stays).
    if (px > maxSize * 3.0) { gl_PointSize = 0.0; gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    float shown = clamp(px, 1.0, maxSize);
    vAlpha = gain * clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    // Ionisation layers: doubly ionised oxygen near the hot star, hydrogen and nitrogen at the rim.
    float k = smoothstep(0.52, 0.86, f + (seed.y - 0.5) * 0.22);
    vec3 oiii = vec3(0.12, 0.92, 0.78);
    vec3 ha = vec3(1.0, 0.16, 0.14);
    vec3 nii = vec3(1.0, 0.32, 0.42);
    vec3 em = mix(oiii, mix(ha, nii, seed.y), k);
    // Before the core is hot the shells only scatter the star's red light off their dust.
    vec3 dim = vec3(0.6, 0.3, 0.14) * dust;
    vColor = mix(dim, em, ion) * seed.w;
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
    float g = exp(-r2 * 3.2) * (1.0 - r2);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/**
 * The smooth light of the nebula on a camera-facing quad: the emission integrated along the line of sight through
 * nested shells (chord lengths in closed form, so the rims come out brighter, as in real nebulae), broken up by
 * noise into filaments. O III fills the inside, Hα and N II make the rim, a faint halo of older shells outside.
 */
const SHELL = {
    vertex: /* glsl */`
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv * 2.0 - 1.0;
    vec4 mv = modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0);
    vec2 scale = vec2(length(modelMatrix[0].xyz), length(modelMatrix[1].xyz));
    mv.xy += position.xy * scale;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec2 vUv;
uniform float intensity;
uniform float dust;
uniform float seed;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
float chord(float b, float r1, float r2) {
    return 2.0 * (sqrt(max(r2 * r2 - b * b, 0.0)) - sqrt(max(r1 * r1 - b * b, 0.0)));
}
void main() {
    #include <logdepthbuf_fragment>
    // Quad half-size is 1.6 nebula radii; slightly elliptical, like most planetary nebulae.
    vec2 q = vUv * 1.6;
    q.y *= 1.12;
    float b = length(q);
    if (b > 1.6) discard;
    vec3 P = vec3(q * 2.6, seed);
    float n = cz_noise(P) + 0.5 * cz_noise(P * 2.03 + 1.3);
#if HQ == 1
    n += 0.25 * cz_noise(P * 4.1 - 2.1);
#endif
    float fil = cz_noise(vec3(q * 9.0, seed + 3.0));
    float wob = 0.06 * cz_noise(vec3(q * 2.0, seed + 7.0));
    float inner = chord(b, 0.0, 0.66 + wob);
    // A barrel seen along its axis: its open ends face us, so the middle shows the O III gas, not the rim.
    float rim = chord(b, 0.6 + wob, 0.9 + wob) * (0.15 + 0.85 * smoothstep(0.3, 0.68, b));
    float halo = chord(b, 0.98, 1.5);
    vec3 oiii = vec3(0.04, 0.62, 0.68);
    vec3 red = mix(vec3(1.0, 0.14, 0.1), vec3(0.95, 0.25, 0.4), 0.5 + 0.5 * fil);
    // Older shells of the thermal pulses: thin concentric arcs in the halo.
    float arcs = 0.5 + 0.5 * cz_sq(sin(b * 30.0 + 5.0 * n)) * smoothstep(-0.1, 0.4, fil);
    vec3 c = oiii * inner * (0.5 + 0.8 * smoothstep(-0.3, 0.5, n)) * 0.75
           + red * rim * (0.25 + 1.0 * smoothstep(-0.2, 0.5, n + 0.4 * fil))
           + red * halo * 0.035 * arcs * (0.6 + n);
    // The dusty superwind before the core is hot: faint orange light scattered off its grains.
    c = mix(c, vec3(0.55, 0.3, 0.15) * (inner * 0.3 + rim), dust);
    gl_FragColor = vec4(c * intensity, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

export default class SunFuture {
    constructor(theatre) {
        this.th = theatre;
        this.duration = KEYS[KEYS.length - 1][0];
        this.camera = {log: LOG[0][1], min: -3.7, max: 5.4, dir: [0.12, 0.6, 1]};
        this.bloom = 0.75;
        this.unit = AU;
        this.target = new THREE.Vector3();
        this.color = new THREE.Color();
        this.hot = new THREE.Color();
        this.cool = new THREE.Color();
    }

    async build() {
        const th = this.th, scene = th.scene;
        this.sky = skyDome(th, 0.2);
        this.sky.rotation.set(-0.5, 0.3, 0.55);
        scene.add(this.sky);

        // The star.
        const seg = byTier(th, [48, 72, 96]);
        this.starMat = starMaterial(th);
        this.star = new THREE.Mesh(new THREE.SphereGeometry(1, seg, Math.round(seg / 2)), this.starMat);
        this.star.renderOrder = 1;
        scene.add(this.star);
        this.corona = glow({value: 1}, '#ffd9a0', 1, 2.4);
        this.corona.renderOrder = 2;
        this.halo = glow({value: 1}, '#ffb070', 0.5, 5.0);
        this.halo.renderOrder = 2;
        scene.add(this.halo, this.corona);

        // Planets, their orbits and the flashes when they are swallowed.
        const geo = new THREE.SphereGeometry(1, 40, 20);
        const circle = [];
        for (let i = 0; i < 256; i++) {
            const a = i / 256 * Math.PI * 2;
            circle.push(new THREE.Vector3(Math.cos(a), 0, -Math.sin(a)));
        }
        this.planets = PLANETS.map((pl, i) => {
            const mat = planetMaterial(th, pl.name, pl.fallback);
            const mesh = new THREE.Mesh(geo, mat);
            mesh.rotation.z = 0.4;
            scene.add(mesh);
            const fade = {value: 0};
            const orbit = line(circle, fade, ORBIT_COLORS[i], 0.32, true);
            orbit.renderOrder = -1;
            scene.add(orbit);
            const flash = glow({value: 1}, '#ffcf8a', 0, 2.2);
            flash.renderOrder = 3;
            scene.add(flash);
            return Object.assign({mesh, mat, orbit, fade, flash, pos: new THREE.Vector3(), r: 0}, pl);
        });
        // When each planet meets the surface (found once by a scan of the model).
        this.planets.forEach((pl) => {
            pl.gone = Infinity;
            for (let p = 0; p <= P_TIP + 0.5; p += 0.01) {
                if (this.radiusAu(p) >= this.orbitOf(pl, p)) { pl.gone = p; break; }
            }
        });

        // The Earth beside the white dwarf, for the size.
        this.earth = new THREE.Mesh(geo, planetMaterial(th, 'earth_day', '#3a6db0'));
        this.earth.material.uniforms.ambient.value = 0.12;
        this.earth.rotation.z = 0.41;
        this.earth.scale.setScalar(REARTH_AU);
        scene.add(this.earth);

        // The nebula.
        const n = byTier(th, [10000, 24000, 45000]);
        this.gain = byTier(th, [0.5, 0.3, 0.2]);
        const rand = random(42);
        const pos = new Float32Array(n * 3), seed = new Float32Array(n * 4);
        const dir = new THREE.Vector3();
        for (let i = 0; i < n; i++) {
            const u = rand();
            const kind = u < 0.55 ? 0 : u < 0.8 ? 1 : u < 0.95 ? 2 : 3;
            // A barrel: the shell is densest at its waist, so pole-on it looks like a ring; clumps from noise.
            let tries = 0;
            for (;;) {
                const z = 2 * rand() - 1, a = rand() * Math.PI * 2, s = Math.sqrt(1 - z * z);
                dir.set(s * Math.cos(a), z, s * Math.sin(a));
                const waist = 0.18 + 0.82 * Math.pow(1 - Math.abs(dir.y), 1.6);
                const clump = fbm3(dir.x * 3.2 + 7, dir.y * 3.2, dir.z * 3.2 - 2);
                const w = (kind === 2 ? 0.6 + 0.4 * waist : waist) * Math.pow(Math.max(0, clump * 1.6 - 0.25), 1.3);
                if (rand() < w || ++tries > 40) break;
            }
            let f, size, bright;
            if (kind === 0) { f = 0.84 + 0.07 * gauss(rand); size = 0.035 + 0.035 * rand(); bright = 1.0; }
            else if (kind === 1) { f = 0.2 + 0.6 * Math.sqrt(rand()); size = 0.07 + 0.06 * rand(); bright = 0.55; }
            else if (kind === 2) {
                f = rand() < 0.6 ? [1.14, 1.3, 1.47][Math.floor(rand() * 3)] + 0.015 * gauss(rand)
                    : 1.05 + 0.8 * rand();
                size = 0.03 + 0.03 * rand(); bright = 0.22;
            } else { f = 0.7 + 0.1 * rand(); size = 0.008 + 0.01 * rand(); bright = 1.6; }
            const stretch = kind === 2 ? 1.25 : 1.08;
            pos.set([dir.x * f, dir.y * f * stretch, dir.z * f], i * 3);
            seed.set([size, kind === 3 ? 0.9 + 0.1 * rand() : rand(), rand(), bright], i * 4);
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        g.setAttribute('seed', new THREE.BufferAttribute(seed, 4));
        this.nebMat = new THREE.ShaderMaterial({
            vertexShader: NEBULA.vertex, fragmentShader: NEBULA.fragment,
            uniforms: {
                radius: {value: 1}, ion: {value: 0}, dust: {value: 0}, grain: {value: 1}, pixel: th.u.pixel,
                gain: {value: 1}, maxSize: {value: byTier(th, [32, 40, 48])}
            },
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        });
        this.nebula = new THREE.Points(g, this.nebMat);
        this.nebula.frustumCulled = false;
        this.nebula.renderOrder = 4;
        // The axis of the barrel towards the first view, so it opens like the Ring nebula.
        const axis = new THREE.Vector3().fromArray(this.camera.dir).normalize();
        this.nebula.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), axis);
        scene.add(this.nebula);
        this.shell = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
            defines: {HQ: th.tier === 'low' ? 0 : 1},
            vertexShader: SHELL.vertex, fragmentShader: SHELL.fragment,
            uniforms: {intensity: {value: 0}, dust: {value: 0}, seed: {value: 4.2}},
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.shell.frustumCulled = false;
        this.shell.renderOrder = 3;
        scene.add(this.shell);
    }

    radiusAu(p) {
        let R = Math.pow(10, logRAt(p));
        // Thermal pulses: the helium shell flares every ~100 000 years and the envelope breathes.
        const w = smooth(44, 45, p) * (1 - smooth(46.8, 47.4, p));
        R *= 1 + 0.13 * w * Math.sin((p - 44) * Math.PI * 2 / 0.8);
        return R * RSUN_AU;
    }

    /** The orbit of a planet: a ∝ 1/M; the Earth is dragged in by the tides before the tip. */
    orbitOf(pl, p) {
        const a = pl.a / massAt(p);
        if (!pl.earth) return a;
        const k = smooth(29.2, 31.45, p);
        return a + (this.radiusAu(p) * 0.985 - a) * k * k;
    }

    update(p) {
        const th = this.th, cam = th.engine.camera;
        const D = Math.pow(10, th.engine.logD);
        this.sky.userData.radius.value = D * 50;

        const R = this.radiusAu(p), T = Math.pow(10, logTAt(p));
        this.R = R;
        this.star.scale.setScalar(R);
        // Granulation: ~30 cells across today; a giant's low gravity makes the cells huge and few.
        const rs = R / RSUN_AU;
        const u = this.starMat.uniforms;
        u.cells.value = Math.max(2.6, 34 / Math.pow(Math.max(rs, 1), 0.42));
        // A white dwarf is a degenerate ball with a thin smooth atmosphere: no visible cells.
        const wdFlag = 1 - smooth(0.03, 0.2, rs);
        u.conv.value = (1 - smooth(9000, 25000, T)) * (1 - wdFlag);
        u.flow.value = p * 0.08;
        u.limbK.value = rs > 5 ? 0.7 : 0.55;
        // The cells a little hotter than the mean, the lanes between them cooler (saturated for the eye).
        blackbody(T * 0.8, this.hot);
        blackbody(T * 0.52, this.cool);
        u.hot.value.copy(this.hot);
        u.cool.value.copy(this.cool);
        // Brightness of the surface for the eye; a cooling white dwarf fades towards a dull ember.
        u.gain.value = Math.min(1.9, 1.35 * Math.pow(T / 5772, 0.3)) *
            (1 - wdFlag * (0.62 - 0.62 * smooth(4500, 30000, T)));
        blackbody(T, this.color);

        // Corona and the light around the star: at least a few pixels, so a star far away stays a point of light.
        const minGlow = D * 0.035;
        const near = smooth(0.004, 0.012, R / D);      // 1 when the disc of the star is big on the screen
        // Less bloom when the surface fills the screen, so the cells stay visible.
        this.bloom = 0.75 - 0.5 * near;
        this.corona.scale.setScalar(Math.max(R * 2.0, minGlow));
        this.corona.material.uniforms.color.value.copy(this.color);
        const giant = smooth(3, 30, rs);
        this.corona.material.uniforms.intensity.value = (0.45 + 0.9 * (1 - near)) * (1 - 0.4 * giant);
        this.halo.scale.setScalar(Math.max(R * (4.5 - 2.2 * giant), minGlow * 3));
        this.halo.material.uniforms.color.value.copy(this.color);
        this.halo.material.uniforms.intensity.value = (0.12 + 0.25 * (1 - near) + 0.2 * giant) *
            (1 - wdFlag * near * (0.7 - 0.4 * smooth(4500, 30000, T)));
        this.corona.material.uniforms.intensity.value *= 1 - wdFlag * near * (0.75 - 0.35 * smooth(4500, 30000, T));

        // Planets.
        const dot = D * 0.0072;
        const heatLight = this.color;
        this.planets.forEach((pl) => {
            const a = this.orbitOf(pl, p);
            const ang = pl.phase + 0.2 * p / Math.pow(pl.a, 1.5);
            pl.pos.set(a * Math.cos(ang), 0, -a * Math.sin(ang));
            const alive = p < pl.gone;
            pl.mesh.visible = alive && D < 80;
            pl.mesh.position.copy(pl.pos);
            pl.mesh.scale.setScalar(Math.max(REARTH_AU * pl.size, dot * pl.size));
            pl.mesh.rotation.y = p * 0.6;
            const mu = pl.mat.uniforms;
            mu.lightColor.value.copy(heatLight).multiplyScalar(Math.min(2.2, 0.9 + 0.4 * Math.log10(Math.max(rs, 1))));
            mu.heat.value = alive ? smooth(2.2, 1.05, a / R) * 1.4 : 0;
            if (pl.earth) mu.dry.value = smooth(4, 7, p);
            if (pl.name === 'venus') mu.dry.value = 0;
            // Orbits appear after the opening look at the Sun and go with their planet.
            pl.fade.value = smooth(1.5, 4.5, p) * (alive ? 1 : 1 - smooth(pl.gone, pl.gone + 1.5, p));
            pl.orbit.scale.setScalar(a);
            pl.orbit.visible = pl.fade.value > 0.002;
            // The flash where it falls in.
            const k = p - pl.gone;
            pl.flash.visible = k > 0 && k < 3;
            if (pl.flash.visible) {
                pl.flash.position.copy(pl.pos);
                pl.flash.scale.setScalar(Math.max(R * 0.4, dot * 8) * (0.6 + 0.8 * smooth(0, 0.6, k)));
                pl.flash.material.uniforms.intensity.value = 2.2 * smooth(0, 0.08, k) * Math.exp(-k * 1.6);
            }
        });

        // The nebula: dusty superwind, then lit by the bare core.
        const rn = Math.pow(10, logNebAt(p));
        const nu = this.nebMat.uniforms;
        nu.radius.value = rn;
        nu.dust.value = smooth(43.5, 46.5, p) * (1 - smooth(48, 50, p)) * 0.3;
        nu.ion.value = smooth(48.6, 51, p) * (1 - smooth(56.5, 61.5, p));
        // Fine grain and knots over the smooth light: small points once the shell is big.
        nu.grain.value = 0.4 - 0.24 * smooth(48.5, 51, p);
        nu.gain.value = this.gain * (1 - 0.6 * smooth(48.5, 51, p));
        this.nebula.visible = nu.dust.value + nu.ion.value > 0.002;
        this.shell.visible = nu.ion.value > 0.002;
        this.shell.scale.setScalar(rn * 1.6);
        this.shell.material.uniforms.intensity.value = 0.42 * nu.ion.value;

        // The Earth for comparison beside the white dwarf; the camera centres both.
        const wd = smooth(57.5, 59.5, p);
        this.earth.visible = wd > 0.001;
        this.earth.material.uniforms.fade.value = wd;
        this.earth.material.uniforms.lightColor.value.copy(this.color).multiplyScalar(1.4);
        this.earth.position.set(R * 2.6 + REARTH_AU * 1.2, 0, 0);
        this.earth.rotation.y = 1.8 + p * 0.05;
        this.target.set((R * 2.6 + REARTH_AU * 1.2) * 0.5 * wd, 0, 0);
        this.cam = cam;
        return this.target;
    }

    autoLog(p) {
        // While the nebula shines the camera keeps it at about a third of the frame from the edges.
        const w = smooth(47.4, 48.6, p) * (1 - smooth(56.2, 57.4, p));
        return keyed(LOG, p) * (1 - w) + (logNebAt(p) + 0.5) * w + portrait(this.th);
    }

    clock(p) {
        const years = (ageAt(p) - 4.6) * 1e9;
        if (years < 3e6) return this.th.lang === 'ky' ? 'бүгүн' : 'сегодня';
        return this.th.later(this.th.years(years));
    }

    rate(speed, p) {
        const h = 0.02;
        const r = (ageAt(Math.min(this.duration, p + h)) - ageAt(Math.max(0, p - h))) /
            (Math.min(this.duration, p + h) - Math.max(0, p - h));
        return this.th.perSecond(this.th.years(Math.max(r * 1e9 * speed, 1)));
    }

    stage(p) { return stageAt(STARTS, p); }

    labels(p) {
        const ky = this.th.lang === 'ky', out = [];
        const D = Math.pow(10, this.th.engine.logD);
        if (D > 0.3 && D < 60) {
            this.planets.forEach((pl) => {
                if (pl.mesh.visible && pl.fade.value > 0.5) out.push({pos: pl.pos, text: ky ? pl.ky : pl.ru});
            });
        }
        if (p > 57.8 && D < 0.01) {
            out.push({pos: this.star.position, text: ky ? 'Ак эргежээл' : 'Белый карлик'});
            out.push({pos: this.earth.position, text: ky ? 'Жер (салыштыруу үчүн)' : 'Земля (для сравнения)'});
        } else if (p > 49 && p < 57.5 && D > 500) {
            this.labelPos = this.labelPos || new THREE.Vector3();
            this.labelPos.set(0, 0, 0);
            out.push({pos: this.labelPos, text: ky ? 'Күндүн өзөгү' : 'Ядро Солнца'});
        } else if (D < 60 && p < 47.5) {
            out.push({pos: this.star.position, text: ky ? 'Күн' : 'Солнце'});
        }
        return out;
    }
}
