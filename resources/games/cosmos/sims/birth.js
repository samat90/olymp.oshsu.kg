/* «Код Вселенной», scenario: the birth of the Solar System. Units: astronomical units; time: years since the start of
 * the collapse, 4.568 billion years ago (the age of the oldest grains in meteorites).
 *
 * A dense fragment of a molecular cloud (10 K, about 20 000 au across in radius), perhaps squeezed by the shock of a
 * nearby supernova (short-lived ²⁶Al in meteorites points to one), collapses from the inside out (Shu 1977): a shell
 * at radius r falls in about a free-fall time, ~100 000 years for the whole. Angular momentum is kept, so the matter
 * spins faster as it falls and lands on a disc at the radius where its spin balances gravity. The protosun gathers
 * 99.8 % of the mass and shines by contraction (Kelvin–Helmholtz); hydrogen fusion starts only after ~50 million
 * years. While it accretes it throws out bipolar jets along the axis (T Tauri stage).
 * In the disc the temperature falls as ~280 K·r^(−1/2): beyond the snow line at ~2.7 au water freezes and there is
 * several times more solid matter, which is why the giants grow there. Dust sticks into pebbles and planetesimals;
 * Jupiter's core forms within ~1 million years and its envelope by ~3–4 (Kruijer et al. 2017), Mars in 2–4 (Dauphas &
 * Pourmand 2011). Growing giants open annular gaps in the gas. After 3–5 million years the young Sun's wind and light
 * blow the gas away (meteorite magnetism: Weiss et al. 2021), the giants stop growing, the belts are left. The rocky
 * planets grow by collisions for 10–100 million years; the last big impact on the Earth made the Moon.
 *
 * Every particle moves on a closed formula of the time (fall, spiral, Kepler turn with a slowed visual rate), worked
 * out in the vertex shader: one draw call, any moment can be shown at once and the scrub works both ways.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {glow, line} from '../level.js';
import {random, gauss, byTier, stageAt, smooth, keyed} from '../theatre.js';
import {curve, skyDome, planetMaterial, starMaterial, blackbody, fbm3, portrait} from './sunfuture.js';

const AU = 1.495978707e11;
const KM_AU = 1 / 1.495978707e8;
const RSUN_AU = 0.00465047;
const R0 = 20000;               // radius of the cloud fragment, au
const T_COLL = 1e5;             // years for the whole fragment to fall in
const R_DISC = 130;             // the disc reaches out to ~130 au
const W = 0.5;                  // visual turn of the disc at 1 au, radians per second of playback
const SNOW = 2.7;

// Playback seconds → log10 of the years since the collapse began.
const LT_KEYS = [[0, 0], [3, 0.5], [4.5, 3.0], [13, 5.0], [22, 6.0], [33, 6.7], [41, 7.0], [52, 8.0], [58, 8.05]];
const ltAt = curve(LT_KEYS);
const yearsAt = (p) => Math.pow(10, ltAt(p));
const STARTS = [0, 4, 10.6, 14.5, 19, 24.5, 32.5, 42.5];
const LOG = [[13, 2.48], [17.5, 2.4], [20.5, 1.3], [23.5, 1.3], [27.5, 2.15], [36, 2.0], [41, 1.95], [46.5, 0.66],
             [51.5, 0.66], [56.5, 1.98], [58, 1.98]];

const PLANETS = [
    {tex: 'mercury', ru: 'Меркурий', ky: 'Меркурий', a: 0.387, km: 2440, dot: 0.55, t0: 1e6, t1: 2e7, gap: 0.12,
     gas: 0, tilt: 0.0, phase: 0.3, fallback: '#8a8580'},
    {tex: 'venus', ru: 'Венера', ky: 'Венера', a: 0.723, km: 6052, dot: 0.85, t0: 1e6, t1: 4e7, gap: 0.09, gas: 0,
     tilt: 3.1, phase: 2.0, fallback: '#d9b77a'},
    {tex: 'earth_day', ru: 'Земля', ky: 'Жер', a: 1.0, km: 6371, dot: 0.9, t0: 1e6, t1: 7e7, gap: 0.09, gas: 0,
     tilt: 0.41, phase: 4.2, fallback: '#3a6db0'},
    {tex: 'mars', ru: 'Марс', ky: 'Марс', a: 1.524, km: 3390, dot: 0.65, t0: 3e5, t1: 4e6, gap: 0.1, gas: 0,
     tilt: 0.44, phase: 5.5, fallback: '#b5643c'},
    {tex: 'jupiter', ru: 'Юпитер', ky: 'Юпитер', a: 5.2, km: 69911, dot: 1.8, t0: 2e5, t1: 4e6, gap: 0.2, gas: 0.95,
     tilt: 0.05, phase: 1.1, fallback: '#c8a888'},
    {tex: 'saturn', ru: 'Сатурн', ky: 'Сатурн', a: 9.58, km: 58232, dot: 1.6, t0: 6e5, t1: 6e6, gap: 0.15, gas: 0.85,
     tilt: 0.47, phase: 3.3, fallback: '#d8c49a', rings: true},
    {tex: 'uranus', ru: 'Уран', ky: 'Уран', a: 19.2, km: 25362, dot: 1.2, t0: 1e6, t1: 9e6, gap: 0.1, gas: 0.6,
     tilt: 1.71, phase: 0.7, fallback: '#9fd6e0'},
    {tex: 'neptune', ru: 'Нептун', ky: 'Нептун', a: 30.07, km: 24622, dot: 1.2, t0: 1.2e6, t1: 1e7, gap: 0.1, gas: 0.6,
     tilt: 0.49, phase: 4.9, fallback: '#4a6fd8'}
];

export const stages = [
    {ru: '4,6 млрд лет назад: холодное облако газа и пыли, −260 °C, поперечником около 0,6 светового года. ' +
         'Возможно, его сжала ударная волна от взрыва сверхновой.',
     ky: '4,6 млрд жыл мурун: газ менен чаңдан турган муздак булут, −260 °C, туурасы 0,6 жарык жылдай. Аны ' +
         'жакынкы супержаңы жылдыздын жарылуу толкуну кысып жиберген болушу мүмкүн.'},
    {ru: 'Тяготение побеждает: за ~100 тыс. лет облако сжимается. Как фигурист, прижавший руки, оно вращается ' +
         'всё быстрее.',
     ky: 'Тартылуу күчү жеңет: ~100 миң жылда булут кысылат. Колдорун денесине кысып алган муз бийчисиндей, ал ' +
         'барган сайын тезирээк айланат.'},
    {ru: 'Вращение сплющивает облако в протопланетный диск размером ~200 а. е. В центре 99,8% вещества ' +
         'собирается в протосолнце.',
     ky: 'Айлануу булутту ~200 а. б. өлчөмүндөгү протопланеталык дискке жалпайтат. Борбордо заттын 99,8% ' +
         'протокүнгө чогулат.'},
    {ru: 'Протосолнце светит за счёт сжатия — ядерные реакции начнутся лишь через ~50 млн лет. Вдоль оси бьют ' +
         'струи газа (джеты).',
     ky: 'Протокүн кысылуунун эсебинен жарык берет — ядролук реакциялар ~50 млн жылдан кийин гана башталат. Огу ' +
         'боюнча газ агымдары (джеттер) атылып чыгат.'},
    {ru: 'Пылинки слипаются в камни, камни — в планетезимали размером в километры. За снеговой линией (2,7 а. е.) ' +
         'замерзает вода, и твёрдого вещества больше.',
     ky: 'Чаң бөлүкчөлөрү жабышып ташка, таштар километрлик планетезималдарга айланат. Кар сызыгынан (2,7 а. б.) ' +
         'ары суу тоңот, ошондуктан катуу зат көбүрөөк.'},
    {ru: 'Ядро Юпитера за 1–3 млн лет набирает массу и захватывает газ. Растущие планеты расчищают в диске ' +
         'кольцевые щели.',
     ky: 'Юпитердин өзөгү 1–3 млн жылда массасын көбөйтүп, газды тартып алат. Өсүп жаткан планеталар дисктен ' +
         'шакек сымал боштуктарды тазалайт.'},
    {ru: 'Через 3–5 млн лет солнечный ветер и излучение выдувают газ. Гиганты перестают расти; остаются пояс ' +
         'астероидов и пояс Койпера.',
     ky: '3–5 млн жылдан кийин Күн шамалы жана нуру газды учуруп кетет. Гиганттар өсүүсүн токтотот; астероиддер ' +
         'алкагы жана Койпер алкагы калат.'},
    {ru: 'Каменные планеты растут в столкновениях 10–100 млн лет. Последний крупный удар о Землю создал Луну — ' +
         'это отдельный сценарий.',
     ky: 'Таш планеталар 10–100 млн жыл бою кагылышуулардан өсөт. Жерге болгон акыркы чоң сокку Айды жаратты — ' +
         'бул өзүнчө сценарий.'}
];

export const note = {
    ru: 'Модель по современным расчётам формирования планет. Тела увеличены, вращение диска замедлено. Планеты ' +
        'показаны на нынешних орбитах, хотя гиганты потом могли сместиться.',
    ky: 'Планеталардын пайда болушунун азыркы эсептери боюнча модель. Нерселер чоңойтулган, дисктин айланышы ' +
        'жайлатылган. Планеталар азыркы орбиталарында көрсөтүлгөн, бирок гиганттар кийин жылышы мүмкүн болгон.'
};

/**
 * All particles of the cloud and the disc. kind (orbit.w): 0 gas, 1 dust, 2 jet, 3 gas that falls onto the star,
 * 4 planetesimals round a growing planet.
 */
const DISC = {
    vertex: /* glsl */`
attribute vec4 orbit;     // disc radius (or planet index), height in scale heights, starting azimuth, kind
attribute vec4 timing;    // landing time (years), landing playback second, size, random
uniform float T;
uniform float lT;
uniform float P;
uniform float pixel;
uniform float gain;
uniform float cloudK;
uniform float maxSize;
uniform float jet;
uniform float heat;
uniform float snow;
uniform vec4 pl[8];       // a, phase, growth, spread of its swarm
uniform vec4 gp[8];       // half-width of the gap, depth in the gas, depth in the dust
varying vec3 vColor;
varying float vAlpha;
varying float vSharp;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
float omega(float r) { return min(${W.toFixed(3)} / (r * sqrt(r) + 1e-6), 2.2); }
vec3 gasColor(float r) {
    vec3 c = mix(vec3(1.0, 0.8, 0.52), vec3(1.0, 0.42, 0.14), smoothstep(0.12, 1.4, r));
    c = mix(c, vec3(0.5, 0.62, 0.95), smoothstep(snow - 0.4, snow + 0.4, r));
    return mix(c, vec3(0.42, 0.42, 0.62), smoothstep(12.0, 60.0, r));
}
vec3 rockColor(float r) {
    return mix(vec3(1.0, 0.64, 0.4), vec3(0.72, 0.84, 1.0), smoothstep(snow - 0.3, snow + 0.3, r));
}
void main() {
    float kind = orbit.w;
    vec3 pos;
    vec3 col;
    float alpha = 1.0;
    float size;
    vSharp = 0.0;
    if (kind > 3.5) {
        // Planetesimals in an arc round the embryo; the swarm shrinks into the planet as it grows.
        int i = int(orbit.x + 0.5);
        vec4 q = pl[i];
        float th = q.y + omega(q.x) * P + position.x * q.w * 1.8;
        float rr = q.x * (1.0 + position.z * q.w * 0.22);
        pos = vec3(rr * cos(th), position.y * q.w * q.x * 0.04, -rr * sin(th));
        alpha = smoothstep(0.02, 0.12, q.z) * (1.0 - smoothstep(0.75, 0.97, q.z)) * 1.6;
        col = rockColor(q.x);
        size = q.x * 0.014 * (0.6 + timing.w);
        vSharp = 1.0;
    } else if (kind > 1.5 && kind < 2.5) {
        // Jets: knots flying out along the axis, widening, Hα red far out.
        float f = fract(timing.w + P * 0.14 * timing.z);
        float dist = 6.0 + 1000.0 * f * f;
        vec2 off = position.yz * (1.5 + dist * 0.035);
        float wig = sin(dist * 0.004 + timing.w) * dist * 0.03;
        pos = vec3(off.x + wig, position.x * dist, off.y);
        col = mix(vec3(0.7, 0.85, 1.0) * 1.5, vec3(1.0, 0.14, 0.24), smoothstep(10.0, 160.0, dist));
        alpha = jet * (1.0 - f) * (0.55 + 0.45 * cz_sq(sin(f * 23.0 + timing.w * 6.0))) * 0.3;
        size = 2.0 + dist * 0.06;
    } else {
        float Tl = timing.x;
        float s = clamp(T / Tl, 0.0, 1.0);
        float left = max(1.0 - s, 1e-6);
        float e = 1.0 - pow(left, 0.6);
        float rd = orbit.x;
        // Gaps: the disc material is pushed away from a growing planet's orbit.
        float rg = rd;
        float gapA = 1.0;
        for (int i = 0; i < 8; i++) {
            float d = rd - pl[i].x;
            float w = gp[i].x;
            float depth = kind > 0.5 && kind < 1.5 ? gp[i].z : gp[i].y;
            rg += sign(d) * w * 0.6 * depth * exp(-d * d / (w * w));
            gapA *= 1.0 - depth * exp(-d * d / (0.3 * w * w));
        }
        float isGas = kind < 0.5 || kind > 2.5 ? 1.0 : 0.0;
        // The young Sun's wind and light clear the gas between 3 and 5 million years, inner parts first.
        float tc = 6.45 + 0.22 * sqrt(rd / 30.0);
        float clear = smoothstep(tc - 0.1, tc + 0.12, lT) * isGas;
        rg *= 1.0 + 2.5 * clear * clear;
        vec3 p0 = position;
        float R = mix(length(p0.xz), rg, e);
        // A flared disc: thickness 3% of the radius at 1 au, 6% at 100 au.
        float H = 0.028 * rg * pow(max(rg, 1e-3), 0.15);
        float settle = isGas > 0.5 ? 1.0 : mix(0.45, 0.12, smoothstep(5.0, 6.2, lT));
        float y = p0.y * pow(left, 1.3) + orbit.y * H * settle * e;
        float spin = s < 1.0 ? 0.02 * P + 2.4 * (1.0 - sqrt(left))
                             : 0.02 * timing.y + 2.4 + omega(rd) * (P - timing.y);
        float phi = orbit.z + spin;
        pos = vec3(R * cos(phi), y, -R * sin(phi));
        float rc = max(length(pos), 0.06);
        // Cold cloud: dim brown and grey-blue. Landing gas heats up and takes the colour of its temperature.
        vec3 cold = mix(vec3(0.55, 0.27, 0.22), vec3(0.28, 0.36, 0.6), cz_sq(timing.w));
        // Infalling gas stays cold until it nears its place in the disc.
        float warm = (1.0 - smoothstep(rd * 1.5 + 15.0, rd * 1.5 + 500.0, R)) * smoothstep(0.5, 0.9, e);
        if (isGas > 0.5) {
            // Surface brightness falls outwards with the temperature (the disc is lit by the young Sun).
            float bright = min(4.0, 2.0 * pow(max(rg, 0.1), -0.7)) * (0.5 + 0.5 * heat);
            col = mix(cold, gasColor(rg) * bright, warm);
            alpha = mix(cloudK, 0.3, warm) * gapA * (1.0 - clear);
            size = mix(0.12, 0.055, warm) * rc;
            if (kind > 2.5) alpha *= 1.0 - smoothstep(0.75, 1.0, s);
        } else {
            // Dust: grains grow into pebbles and planetesimals; most are swept up by the planets, the belts stay.
            float grow = smoothstep(5.0, 6.5, lT);
            col = mix(cold * 0.4, rockColor(rg) * (0.7 + 0.7 * grow) * min(1.5, 1.6 * pow(max(rg, 0.1), -0.3)), warm);
            float belt = (rd > 2.1 && rd < 3.3) || (rd > 30.0 && rd < 50.0) ? 1.0 : 0.0;
            float keep = belt * step(timing.w, 0.4);
            float lta = rd < 4.0 ? 7.45 : (rd < 35.0 ? 6.85 : (rd < 50.0 ? 7.7 : 7.2));
            float swept = smoothstep(lta - 0.45, lta + 0.45, lT) * (1.0 - 0.7 * keep);
            alpha = mix(cloudK * 0.3, 0.45 + 0.75 * grow, warm) * gapA * (1.0 - swept);
            size = (0.006 + 0.008 * grow) * rc * (0.7 + 0.6 * timing.z) + 0.004;
            vSharp = 0.6 + 0.4 * grow;
        }
    }
    vec4 mv = modelViewMatrix * vec4(pos, 1.0);
    float d = max(-mv.z, 1e-6);
    float px = size * pixel / d;
    if (alpha < 0.003 || px > maxSize * 3.0) {
        gl_PointSize = 0.0;
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        vAlpha = 0.0;
        vColor = vec3(0.0);
        return;
    }
    float shown = clamp(px, 1.0, maxSize);
    vAlpha = gain * alpha * clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    vColor = col;
    gl_PointSize = shown;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vColor;
varying float vAlpha;
varying float vSharp;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float g = exp(-r2 * mix(3.0, 10.0, vSharp)) * (1.0 - r2);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/**
 * The smooth light of the disc on its plane: brightness and colour from the temperature (~280 K·r^(−1/2)), the snow
 * line, the gaps of the growing planets with brighter edges (as ALMA sees in young discs like HL Tau), turbulent
 * streaks that turn with the disc, the disc growing from the inside out and the gas blown away from the inside.
 */
const SHEET = {
    vertex: /* glsl */`
varying vec2 vPlane;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 w = modelMatrix * vec4(position, 1.0);
    vPlane = w.xz;
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform float lT;
uniform float P;
uniform float edge;
uniform float gain;
uniform float heat;
uniform float snow;
uniform vec4 pl[8];
uniform vec4 gp[8];
varying vec2 vPlane;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    float r = length(vPlane);
    if (r > edge * 1.15 || r < 0.03) discard;
    float phi = cz_atan(-vPlane.y, vPlane.x);
    float om = min(${W.toFixed(3)} / (r * sqrt(r) + 1e-6), 2.2);
    // Streaks that turn with the disc (slowed, so they do not wind up too tight).
    float a = phi - om * P * 0.12;
    vec3 q = vec3(cos(a) * 3.0, sin(a) * 3.0, log(r) * 5.0);
    float n = cz_noise(q);
#if HQ == 1
    n += 0.5 * cz_noise(q * 2.3 + 1.7);
#endif
    float rings = 0.85 + 0.15 * cz_noise(vec3(log(r) * 18.0, 0.0, 2.0));
    float bright = min(3.5, 1.2 * pow(r, -0.5)) * (0.65 + 0.45 * n) * rings;
    float gaps = 1.0;
    for (int i = 0; i < 8; i++) {
        float d = r - pl[i].x;
        float w = gp[i].x;
        float depth = gp[i].y;
        gaps *= 1.0 - depth * exp(-d * d / (w * w));
        gaps += 0.45 * depth * exp(-cz_sq((abs(d) - 1.5 * w) / (0.5 * w)));
    }
    vec3 c = mix(vec3(1.0, 0.8, 0.5), vec3(1.0, 0.48, 0.16), smoothstep(0.12, 1.4, r));
    c = mix(c, vec3(0.36, 0.56, 1.0), smoothstep(snow - 0.4, snow + 0.4, r));
    c = mix(c, vec3(0.45, 0.42, 0.78), smoothstep(15.0, 80.0, r));
    float tc = 6.45 + 0.22 * sqrt(r / 30.0);
    float clear = smoothstep(tc - 0.1, tc + 0.12, lT);
    float grow = smoothstep(edge * 1.15, edge * 0.7, r);
    float hole = smoothstep(0.03, 0.08, r);
    gl_FragColor = vec4(c * bright * gaps * grow * hole * (1.0 - clear) * (0.4 + 0.6 * heat) * gain, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The supernova's shock front: a huge thin shell, bright where it is seen edge-on, torn into filaments. */
const SHOCK = {
    vertex: /* glsl */`
varying vec3 vNormalV;
varying vec3 vPosV;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 w = modelMatrix * vec4(position, 1.0);
    vWorld = position;
    vec4 mv = viewMatrix * w;
    vPosV = mv.xyz;
    vNormalV = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform float fade;
varying vec3 vNormalV;
varying vec3 vPosV;
varying vec3 vWorld;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 V = -vPosV / max(length(vPosV), 1e-9);
    float edge = 1.0 - abs(dot(normalize(vNormalV), V));
    float rim = edge * edge * edge;
    float n = cz_noise(vWorld * 7.0) + 0.5 * cz_noise(vWorld * 15.0 + 3.0);
    float fil = smoothstep(0.05, 0.6, n) * (0.3 + 0.7 * smoothstep(-0.2, 0.5, cz_noise(vWorld * 31.0)));
    vec3 col = mix(vec3(1.0, 0.25, 0.2), vec3(0.3, 0.75, 1.0), smoothstep(-0.3, 0.4, n));
    gl_FragColor = vec4(col * rim * fil * fade * 0.9, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Saturn's rings: the radial strip of the texture, lit on both faces. */
const RING = {
    vertex: /* glsl */`
varying float vR;
varying vec3 vPosW;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vR = (length(position.xy) - 1.24) / (2.27 - 1.24);
    vec4 w = modelMatrix * vec4(position, 1.0);
    vPosW = w.xyz;
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform sampler2D map;
uniform float fade;
uniform vec3 lightColor;
varying float vR;
varying vec3 vPosW;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec4 c = texture2D(map, vec2(clamp(vR, 0.0, 1.0), 0.5));
    gl_FragColor = vec4(c.rgb * (0.12 + 0.9 * lightColor) * fade, c.a * fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

export default class Birth {
    constructor(theatre) {
        this.th = theatre;
        this.duration = LT_KEYS[LT_KEYS.length - 1][0];
        this.camera = {log: 4.66, min: -0.5, max: 5.2, dir: [0.1, 0.72, 1]};
        this.bloom = 0.8;
        this.unit = AU;
        this.target = new THREE.Vector3();
        this.color = new THREE.Color();
    }

    async build() {
        const th = this.th, scene = th.scene;
        this.sky = skyDome(th, 0.16);
        this.sky.rotation.set(0.35, 0.8, -0.4);
        scene.add(this.sky);
        this.buildParticles();

        // The supernova shock, coming in from one side.
        this.shockMat = new THREE.ShaderMaterial({
            vertexShader: SHOCK.vertex, fragmentShader: SHOCK.fragment, uniforms: {fade: {value: 1}},
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
        });
        this.shock = new THREE.Mesh(new THREE.SphereGeometry(1, 96, 48), this.shockMat);
        this.shock.position.set(1.5e5, 1.5e4, -3.5e4);
        this.shock.frustumCulled = false;
        this.shock.renderOrder = 1;
        scene.add(this.shock);

        // The protosun.
        this.starMat = starMaterial(th);
        this.star = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 24), this.starMat);
        this.star.renderOrder = 2;
        scene.add(this.star);
        this.sunGlow = glow({value: 1}, '#ffb070', 0, 2.2);
        this.sunHalo = glow({value: 1}, '#ff9a50', 0, 4.0);
        this.sunGlow.renderOrder = 3;
        this.sunHalo.renderOrder = 3;
        scene.add(this.sunHalo, this.sunGlow);

        // Planets, the rings of Saturn, the orbits and the snow line.
        const geo = new THREE.SphereGeometry(1, 40, 20);
        const circle = [];
        for (let i = 0; i < 256; i++) {
            const a = i / 256 * Math.PI * 2;
            circle.push(new THREE.Vector3(Math.cos(a), 0, -Math.sin(a)));
        }
        this.planets = PLANETS.map((pl) => {
            const mat = planetMaterial(th, pl.tex, pl.fallback);
            mat.uniforms.ambient.value = 0.04;
            const mesh = new THREE.Mesh(geo, mat);
            mesh.rotation.z = pl.tilt;
            mesh.renderOrder = 2;
            scene.add(mesh);
            const fade = {value: 0};
            const orbit = line(circle, fade, '#8fb4ff', 0.22, true);
            orbit.scale.setScalar(pl.a);
            orbit.renderOrder = -1;
            scene.add(orbit);
            let ring = null;
            if (pl.rings) {
                ring = new THREE.Mesh(new THREE.RingGeometry(1.24, 2.27, 128, 1), new THREE.ShaderMaterial({
                    vertexShader: RING.vertex, fragmentShader: RING.fragment,
                    uniforms: {map: {value: th.texture('saturn_ring', '#c8b48a')}, fade: {value: 1},
                               lightColor: {value: new THREE.Color(1, 1, 1)}},
                    transparent: true, depthWrite: false, side: THREE.DoubleSide
                }));
                ring.rotation.x = -Math.PI / 2;
                ring.renderOrder = 3;
                mesh.add(ring);
            }
            return Object.assign({mesh, mat, fade, orbit, ring, pos: new THREE.Vector3(), g: 0}, pl);
        });
        this.snowFade = {value: 0};
        this.snowLine = line(circle, this.snowFade, '#9fc8ff', 0.35, true);
        this.snowLine.scale.setScalar(SNOW);
        scene.add(this.snowLine);
        this.snowPos = new THREE.Vector3(SNOW * Math.cos(-0.5), 0, -SNOW * Math.sin(-0.5));
        this.beltPos = [new THREE.Vector3(2.75 * Math.cos(2.4), 0, -2.75 * Math.sin(2.4)),
                        new THREE.Vector3(42 * Math.cos(2.2), 0, -42 * Math.sin(2.2))];
    }

    buildParticles() {
        const th = this.th;
        const n = byTier(th, [20000, 45000, 80000]);
        const rand = random(17);
        const pos = new Float32Array(n * 3), orbit = new Float32Array(n * 4), timing = new Float32Array(n * 4);
        const nPl = Math.round(n * 0.04 / PLANETS.length);
        let k = 0;
        const put = (x, y, z, o0, o1, o2, kind, t0, t1, t2, t3) => {
            pos[k * 3] = x; pos[k * 3 + 1] = y; pos[k * 3 + 2] = z;
            orbit[k * 4] = o0; orbit[k * 4 + 1] = o1; orbit[k * 4 + 2] = o2; orbit[k * 4 + 3] = kind;
            timing[k * 4] = t0; timing[k * 4 + 1] = t1; timing[k * 4 + 2] = t2; timing[k * 4 + 3] = t3;
            k++;
        };
        // Planetesimal swarms.
        for (let i = 0; i < PLANETS.length; i++) {
            for (let j = 0; j < nPl; j++) put(gauss(rand), gauss(rand), gauss(rand), i, 0, 0, 4, 0, 0, 1, rand());
        }
        // Jets.
        const nJet = Math.round(n * 0.08);
        for (let j = 0; j < nJet; j++) {
            const side = rand() < 0.5 ? -1 : 1;
            put(side, gauss(rand) * 0.6, gauss(rand) * 0.6, 0, 0, 0, 2, 0, 0, 0.7 + 0.6 * rand(), rand());
        }
        // Gas, dust and the gas that ends in the star. The disc radius comes from the angular momentum: the inner
        // cloud lands first and close in (inside-out collapse), the outer cloud last and far out.
        const span = Math.log(R_DISC / 0.25);
        while (k < n) {
            const u = rand();
            const kind = u < 0.68 ? 0 : u < 0.93 ? 1 : 3;
            let rd, f;
            if (kind === 3) {
                rd = 0.004 + 0.03 * rand();
                f = 0.05 + 0.95 * Math.pow(rand(), 0.7);
            } else {
                rd = 0.25 * Math.exp(span * Math.pow(rand(), 1.1));
                f = Math.min(1, Math.max(0.08, Math.pow(rd / R_DISC, 0.3) * (0.75 + 0.35 * rand())));
            }
            // Turbulent, filamentary structure of the fragment: directions are kept where a ridged noise is high.
            const q = 2.4 / R0;
            let x, y, w;
            for (let tries = 0; ; tries++) {
                const z = 2 * rand() - 1, a = rand() * Math.PI * 2, sz = Math.sqrt(1 - z * z);
                x = sz * Math.cos(a) * f * R0; y = z * f * R0 * 0.85; w = sz * Math.sin(a) * f * R0;
                const ridge = 1 - Math.abs(2 * fbm3(x * q * 1.7 + 11, y * q * 1.7, w * q * 1.7) - 1);
                if (tries > 10 || rand() < Math.pow(ridge, 4) * 1.4) break;
            }
            x += (fbm3(x * q + 1.3, y * q, w * q) - 0.5) * 0.7 * R0;
            y += (fbm3(x * q, y * q + 4.1, w * q) - 0.5) * 0.5 * R0;
            w += (fbm3(x * q, y * q, w * q + 8.7) - 0.5) * 0.7 * R0;
            const r0 = Math.hypot(x, y, w) / R0;
            const Tl = Math.max(2000, T_COLL * Math.pow(Math.min(1.2, r0), 1.5) * (0.8 + 0.4 * rand()));
            put(x, y, w, rd, gauss(rand), Math.atan2(-w, x), kind, Tl, this.playbackOf(Tl), rand(), rand());
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        g.setAttribute('orbit', new THREE.BufferAttribute(orbit, 4));
        g.setAttribute('timing', new THREE.BufferAttribute(timing, 4));
        const pl = [], gp = [];
        for (let i = 0; i < 8; i++) {
            pl.push(new THREE.Vector4(PLANETS[i].a, 0, 0, 0));
            gp.push(new THREE.Vector4(1, 0, 0, 0));
        }
        this.u = {
            T: {value: 1}, lT: {value: 0}, P: {value: 0}, pixel: th.u.pixel,
            gain: {value: byTier(th, [0.32, 0.19, 0.12])}, cloudK: {value: 0.25},
            maxSize: {value: byTier(th, [28, 36, 44])}, jet: {value: 0}, heat: {value: 0}, snow: {value: SNOW},
            pl: {value: pl}, gp: {value: gp}
        };
        this.mat = new THREE.ShaderMaterial({
            vertexShader: DISC.vertex, fragmentShader: DISC.fragment, uniforms: this.u,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        });
        this.points = new THREE.Points(g, this.mat);
        this.points.frustumCulled = false;
        this.points.renderOrder = 4;
        th.scene.add(this.points);
        // The smooth disc under the particles.
        this.sheetU = {lT: this.u.lT, P: this.u.P, edge: {value: 0.1}, gain: {value: 0.85}, heat: this.u.heat,
                       snow: this.u.snow, pl: this.u.pl, gp: this.u.gp};
        this.sheet = new THREE.Mesh(new THREE.CircleGeometry(R_DISC * 1.2, 160), new THREE.ShaderMaterial({
            defines: {HQ: th.tier === 'low' ? 0 : 1},
            vertexShader: SHEET.vertex, fragmentShader: SHEET.fragment, uniforms: this.sheetU,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide
        }));
        this.sheet.rotation.x = -Math.PI / 2;
        this.sheet.frustumCulled = false;
        this.sheet.renderOrder = 3;
        th.scene.add(this.sheet);
    }

    /** The playback second at which `years` have passed (the timeline is monotonic: bisection). */
    playbackOf(years) {
        const l = Math.log10(Math.max(years, 1));
        let a = 0, b = this.duration || LT_KEYS[LT_KEYS.length - 1][0];
        for (let i = 0; i < 40; i++) {
            const m = (a + b) / 2;
            if (ltAt(m) < l) a = m; else b = m;
        }
        return (a + b) / 2;
    }

    /** Radius of the falling envelope (au) for the camera. */
    envelope(T) {
        return R0 * Math.pow(Math.max(0, 1 - T / T_COLL), 0.6) + R_DISC;
    }

    update(p) {
        const th = this.th, u = this.u;
        const D = Math.pow(10, th.engine.logD);
        this.sky.userData.radius.value = D * 50;
        const lT = ltAt(p), T = Math.pow(10, lT);
        u.T.value = T;
        u.lT.value = lT;
        u.P.value = p;
        u.jet.value = smooth(4.2, 4.7, lT) * (1 - smooth(5.9, 6.5, lT));
        u.heat.value = smooth(3.8, 5.2, lT);
        // The disc grows from the inside out: the landing radius of the matter that has fallen in by now.
        const edge = R_DISC * Math.pow(Math.min(1, T / T_COLL), 2.2);
        this.sheetU.edge.value = Math.max(0.05, edge);
        this.sheet.visible = edge > 0.06 && lT < 6.95;
        // The cloud is faint while it is big; the gain per particle follows the camera so the light stays even.
        u.cloudK.value = 0.3;

        // The shock front sweeps across the cloud in the first seconds.
        const rs = this.shock.position.length() - 1.7 * R0 + p * 0.6 * R0;
        this.shock.scale.setScalar(rs);
        this.shockMat.uniforms.fade.value = 1 - smooth(3.5, 7, p);
        this.shock.visible = p < 7;

        // The protosun: a red glow inside the core, then a T Tauri star of ~2.5 R☉ that contracts towards 1 R☉.
        const born = smooth(3.6, 4.9, lT);
        const Rs = (2.6 - 1.6 * smooth(6, 7.7, lT)) * RSUN_AU;
        const Ts = 3800 + 1900 * smooth(5, 7.7, lT);
        this.star.scale.setScalar(Rs);
        this.star.visible = born > 0.01;
        const su = this.starMat.uniforms;
        blackbody(Ts * 0.8, su.hot.value);
        blackbody(Ts * 0.52, su.cool.value);
        su.cells.value = 18;
        su.flow.value = p * 0.08;
        su.gain.value = 1.35 * born;
        blackbody(Ts, this.color);
        const minGlow = D * 0.04;
        this.sunGlow.scale.setScalar(Math.max(Rs * 2.2, minGlow * (0.4 + 0.6 * born)));
        this.sunGlow.material.uniforms.color.value.copy(this.color);
        this.sunGlow.material.uniforms.intensity.value = 1.6 * born;
        this.sunHalo.scale.setScalar(Math.max(Rs * 6, minGlow * 4));
        this.sunHalo.material.uniforms.color.value.copy(this.color);
        this.sunHalo.material.uniforms.intensity.value = 0.35 * born;

        // Planets: grow on their own timescales; swarms, gaps and orbits follow.
        const gasLeft = 1 - smooth(6.45, 6.75, lT);
        this.planets.forEach((pl, i) => {
            const g = smooth(Math.log10(pl.t0), Math.log10(pl.t1), lT);
            pl.g = g;
            const om = Math.min(W / Math.pow(pl.a, 1.5), 2.2);
            const ang = pl.phase + om * p;
            pl.pos.set(pl.a * Math.cos(ang), 0, -pl.a * Math.sin(ang));
            const real = pl.km * KM_AU;
            const shown = Math.max(real, D * 0.0042 * pl.dot) * Math.pow(Math.max(g, 1e-3), 0.6);
            pl.mesh.visible = g > 0.03 && D < 600;
            pl.mesh.position.copy(pl.pos);
            pl.mesh.scale.setScalar(shown);
            pl.mesh.rotation.y = p * (i < 4 ? 0.5 : 1.2);
            pl.mat.uniforms.lightColor.value.copy(this.color).multiplyScalar(born * 1.3);
            pl.mat.uniforms.fade.value = smooth(0.03, 0.12, g);
            if (pl.ring) {
                pl.ring.material.uniforms.lightColor.value.copy(this.color).multiplyScalar(born);
                pl.ring.material.uniforms.fade.value = smooth(0.6, 0.9, g);
            }
            u.pl.value[i].set(pl.a, pl.phase, g, 0.3 * (1 - g) + 0.02);
            u.gp.value[i].set(pl.a * pl.gap * 1.15, pl.gas * smooth(0.35, 0.85, g), 0.9 * smooth(0.25, 0.9, g), 0);
            pl.fade.value = smooth(6.6, 6.9, lT);
            pl.orbit.visible = pl.fade.value > 0.002;
        });
        this.snowFade.value = smooth(5.1, 5.5, lT) * gasLeft;
        this.snowLine.visible = this.snowFade.value > 0.002;
        return this.target;
    }

    autoLog(p) {
        if (p < 13) return Math.log10(2.3 * this.envelope(yearsAt(p))) + portrait(this.th);
        return keyed(LOG, p) + portrait(this.th);
    }

    clock(p) {
        const T = yearsAt(p);
        if (T < 100) return this.th.ago(this.th.years(4.568e9));
        return this.th.later(this.th.years(T));
    }

    rate(speed, p) {
        const h = 0.02, a = Math.max(0, p - h), b = Math.min(this.duration, p + h);
        const r = (yearsAt(b) - yearsAt(a)) / (b - a);
        return this.th.perSecond(this.th.years(Math.max(1, r * speed)));
    }

    stage(p) { return stageAt(STARTS, p); }

    labels(p) {
        const ky = this.th.lang === 'ky', out = [];
        const D = Math.pow(10, this.th.engine.logD), lT = ltAt(p);
        if (lT > 4.6 && D < 3000) {
            const young = lT < 7.6;
            const name = young ? (ky ? 'Протокүн' : 'Протосолнце') : (ky ? 'Күн' : 'Солнце');
            out.push({pos: this.star.position, text: name});
        }
        if (this.snowFade.value > 0.5 && D < 60) {
            out.push({pos: this.snowPos, text: ky ? 'Кар сызыгы' : 'Снеговая линия'});
        }
        this.planets.forEach((pl, i) => {
            if (pl.g < 0.45 || !pl.mesh.visible) return;
            if ((i < 4 && D < 25) || (i >= 4 && D > 8 && D < 500)) out.push({pos: pl.pos, text: ky ? pl.ky : pl.ru});
        });
        if (lT > 6.9) {
            if (D < 25 && D > 3) out.push({pos: this.beltPos[0], text: ky ? 'Астероиддер алкагы' : 'Пояс астероидов'});
            if (D > 40) out.push({pos: this.beltPos[1], text: ky ? 'Койпер алкагы' : 'Пояс Койпера'});
        }
        return out;
    }
}
