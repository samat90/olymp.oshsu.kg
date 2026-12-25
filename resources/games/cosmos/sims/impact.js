/* «Код Вселенной», scenario: the Chicxulub impact 66 million years ago. Units: Earth radii and seconds.
 *
 * An asteroid about 10 km across comes in from the north-east at about 60° to the horizon and 20 km/s (Collins et al.
 * 2020) and hits the shallow sea off Yucatán (21.4° N, 89.5° W) with an energy of about 4·10²³ J — some 10⁸ megatons
 * of TNT. It crosses the air in a few seconds; the bow shock heats the air to tens of thousands of kelvin. The
 * crater is 180 km wide. The fireball and the blast burn everything for a thousand kilometres and more; the ejecta
 * fly on ballistic Kepler orbits (GM = 3.986·10¹⁴ m³/s²) round the planet and come down within hours, heating the
 * upper air all over the globe (the heat pulse, Robertson et al. 2004). Soot of the fires and dust spread round the
 * world within weeks and keep out most of the sunlight for months — the impact winter (Toon et al. 2016). About 75 %
 * of species died out, the dinosaurs other than birds among them. Alvarez et al. found the iridium layer in 1980;
 * Hildebrand et al. tied it to the buried crater under Yucatán in 1991.
 *
 * The ejecta are analytic (Kepler's equation in the vertex shader), so any moment can be shown at once.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {glow} from '../level.js';
import {random, gauss, byTier, stageAt, smooth} from '../theatre.js';
import {HEAT, KEPLER, timeline, starfield, fitLog} from './moon.js';

const R_EARTH = 6.371e6;
const MU = 3.986e14 / Math.pow(R_EARTH, 3);
const KM = 1e3 / R_EARTH;
const YEAR = 3.15576e7;
const LAT = 21.4 * Math.PI / 180;
const LON = -89.5 * Math.PI / 180;
const R_AST = 5 * KM;
const V_AST = 20 * KM;
const ELEVATION = 60 * Math.PI / 180;
const CRATER = 90 * KM;                     // angular radius of the 180 km crater on the unit sphere
const AIR = 140 * KM;                       // where the air begins to glow around the body
const OMEGA = 2 * Math.PI / 86164;
const CAP = 100;                            // the Earth turns at most this many model seconds per playback second

const TIMELINE = [
    [0, -300, 'lin'], [9, -6, 'lin'], [14, 0, 'lin'], [15.5, 2, 'log'], [21, 120, 'log'], [28, 7200, 'log'],
    [36, 3 * 86400, 'log'], [46, YEAR, 'log'], [55, 10 * YEAR, 'log'], [62, 1e6 * YEAR, '']
];
const STARTS = [0, 9, 14, 21, 28, 36, 46, 55];

export const stages = [
    {ru: '66 млн лет назад. Астероид поперечником около 10 км летит к Земле со скоростью 20 км/с.',
     ky: '66 млн жыл мурун. Диаметри 10 кмдей астероид Жерди көздөй 20 км/с ылдамдыкта учуп келет.'},
    {ru: 'Атмосферу он пролетает за несколько секунд. Воздух перед ним раскаляется до десятков тысяч градусов.',
     ky: 'Ал атмосферадан бир нече секундда өтөт. Анын алдындагы аба он миңдеген градуска чейин ысыйт.'},
    {ru: 'Удар у полуострова Юкатан с энергией около 100 млн мегатонн. Возникает кратер Чиксулуб шириной 180 км.',
     ky: 'Юкатан жарым аралына 100 млн мегатоннадай энергия менен сокку тиет. Туурасы 180 км Чиксулуб кратери пайда ' +
         'болот.'},
    {ru: 'Огненный шар и ударная волна выжигают всё на тысячи километров. Обломки летят вокруг планеты по ' +
         'баллистическим траекториям.',
     ky: 'От шары жана сокку толкуну миңдеген километрге чейин баарын күйгүзөт. Сыныктар планетаны айланып, ' +
         'баллистикалык жол менен учат.'},
    {ru: 'Через несколько часов обломки падают по всей Земле. Верхний воздух раскаляется, небо светится красным, ' +
         'вспыхивают лесные пожары.',
     ky: 'Бир нече сааттан кийин сыныктар бүт Жерге түшөт. Жогорку аба ысып, асман кызарып жанат, токойлор ' +
         'өрттөнөт.'},
    {ru: 'Сажа и пыль за несколько недель окутывают планету. Солнечного света почти нет, фотосинтез останавливается.',
     ky: 'Көө менен чаң бир нече жуманын ичинде планетаны каптайт. Күн нуру дээрлик жетпей, фотосинтез токтойт.'},
    {ru: 'Ударная зима длится годы. Вымирают около 75% видов, в том числе все нептичьи динозавры. Выживают мелкие ' +
         'млекопитающие и птицы.',
     ky: 'Соккудан кийинки кыш бир нече жылга созулат. Түрлөрдүн 75%ке жакыны, анын ичинде канаттуулардан башка ' +
         'бардык динозаврлар кырылат. Майда сүт эмүүчүлөр жана канаттуулар аман калат.'},
    {ru: 'Небо очищается, жизнь восстанавливается. Слой иридия нашёл Альварес в 1980 г., кратер под Юкатаном ' +
         'подтвердили в 1991 г.',
     ky: 'Асман тазаланып, тиричилик калыбына келет. Иридий катмарын 1980-жылы Альварес тапкан, Юкатандын ' +
         'астындагы кратер 1991-жылы ырасталган.'}
];

export const note = {
    ru: 'Материки показаны такими, как сегодня: 66 млн лет назад они стояли похоже, но не так же, и льда на полюсах ' +
        'не было. Облака пыли и ход времени упрощены.',
    ky: 'Материктер бүгүнкүдөй көрсөтүлгөн: 66 млн жыл мурун алар ушуга окшош, бирок башкачараак жайгашкан, ' +
        'уюлдарда муз болгон эмес. Чаң булуттары жана убакыт жөнөкөйлөтүлгөн.'
};

const SURFACE_VERT = /* glsl */`
varying vec3 vLocal;
varying vec3 vNormalW;
varying vec3 vWorld;
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv;
    vLocal = normalize(position);
    vec4 w = modelMatrix * vec4(position, 1.0);
    vWorld = w.xyz;
    vNormalW = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * w;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const SURFACE_HEAD = /* glsl */`
varying vec3 vLocal;
varying vec3 vNormalW;
varying vec3 vWorld;
varying vec2 vUv;
uniform vec3 sunDir;
uniform vec3 impactDir;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${HEAT}
// The angle between two unit vectors, precise for small angles too (the crater is 0.014 rad across).
float cz_angle(vec3 a, vec3 b) { return 2.0 * asin(clamp(length(a - b) * 0.5, 0.0, 1.0)); }
float speckle(vec3 p) { return smoothstep(0.1, 0.5, cz_noise(p * 420.0)); }
`;

/** The Earth of the Cretaceous: today's map without the ice, the impact, the fires and the winter. */
const EARTH = {
    vertex: SURFACE_VERT,
    fragment: /* glsl */`
${SURFACE_HEAD}
uniform sampler2D dayMap;
uniform sampler2D specMap;
uniform float crater;
uniform float craterR;
uniform float heatLeft;
uniform float scar;
uniform float front;
uniform float ring;
uniform float scorch;
uniform float fire;
uniform float fireReach;
uniform float snow;
uniform float dim;
uniform float detail;
uniform float time;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    vec3 V = normalize(cameraPosition - vWorld);
    float ndl = dot(N, sunDir);
    vec3 day = texture2D(dayMap, vUv).rgb;
    float ocean = smoothstep(0.25, 0.6, texture2D(specMap, vUv).r);
    vec3 P = normalize(vLocal);
    float lat = abs(P.y);
    float n1 = cz_noise(P * 9.0);
    // No ice caps then: white polar land becomes forest and tundra, sea ice becomes sea.
    float white = smoothstep(0.42, 0.7, min(day.r, min(day.g, day.b)));
    float polar = smoothstep(0.72, 0.86, lat + 0.05 * n1);
    vec3 forest = mix(vec3(0.045, 0.075, 0.03), vec3(0.11, 0.1, 0.06), 0.5 + n1);
    vec3 sea = vec3(0.012, 0.04, 0.085);
    day = mix(day, mix(forest, sea, ocean), white * polar);
    // A warm, wet world: greener land.
    day = mix(day, day * vec3(0.82, 1.06, 0.74), (1.0 - ocean) * 0.6);
    float d = detail * (cz_noise(P * 900.0) * 0.5 + cz_noise(P * 2600.0) * 0.3);
    day *= 1.0 + d * (1.0 - 0.6 * ocean);
    float al = cz_angle(P, impactDir);
    // Burnt land around the impact, the winter's snow.
    float burnt = scorch * smoothstep(front * 1.05 + 0.02, front * 0.8, al) * (1.0 - ocean);
    day = mix(day, vec3(0.025, 0.02, 0.018), burnt * 0.85);
    float snowy = snow * (1.0 - ocean) * smoothstep(0.15, 0.55, lat + 0.25 * n1);
    day = mix(day, vec3(0.62, 0.64, 0.68), snowy);
    float sun = max(ndl, 0.0) * dim;
    vec3 color = day * (0.006 + 1.5 * sun);
    vec3 H = normalize(sunDir + V);
    float nh = max(dot(N, H), 0.0);
    color += vec3(1.0, 0.9, 0.75) * (pow(nh, 400.0) * 0.7 + pow(nh, 40.0) * 0.025) * ocean * sun;
    color += vec3(0.03, 0.08, 0.2) * pow(1.0 - max(dot(N, V), 0.0), 1.5) * sun;
    // The crater: molten floor, raised rim, the central peak ring.
    float cr = al / max(craterR, 1e-5);
    if (crater > 0.0 && cr < 1.4) {
        float floorM = 1.0 - smoothstep(0.75, 0.95, cr);
        float rim = exp(-cz_sq((cr - 1.0) / 0.1));
        float peak = exp(-cz_sq((cr - 0.45) / 0.07));
        float melt = 0.7 + 0.3 * cz_noise(P * 4000.0 + time * 0.05);
        vec3 hot = cz_bb(crater) * cz_glowOf(crater);
        color = mix(color, vec3(0.02, 0.018, 0.016) * (0.2 + sun), max(floorM, rim) * 0.9 * scar);
        color += hot * (floorM * melt + 0.35 * peak + 0.25 * rim) * heatLeft;
    }
    // The front of fire and blast running out from the impact.
    float w = 0.002 + front * 0.03;
    float lick = cz_noise(P * 260.0) + 0.5 * cz_noise(P * 900.0);
    float fr = ring * exp(-cz_sq((al - front + w * 0.6 * lick) / w)) * clamp(0.45 + 0.9 * lick, 0.0, 1.4);
    float behind = ring * smoothstep(front, front - 4.0 * w, al) * smoothstep(front - 14.0 * w, front - 4.0 * w, al);
    color += cz_bb(2100.0) * 2.4 * fr + cz_bb(1300.0) * 0.5 * behind * speckle(P);
    // Wildfires: specks on land, near the impact first and then everywhere.
    float region = smoothstep(-0.02, 0.3, cz_noise(P * 5.0 + 1.7) + 0.3 * n1);
    float speck = smoothstep(0.28, 0.6, cz_noise(P * 110.0) + 0.35 * cz_noise(P * 330.0)) * region;
    float reach = smoothstep(fireReach + 0.12, fireReach - 0.12, al);
    float burning = fire * reach * speck * (1.0 - ocean) * (1.0 - snowy);
    float flicker = 0.7 + 0.3 * sin(time * 9.0 + n1 * 30.0);
    color += cz_bb(1250.0) * 1.1 * burning * flicker * (1.0 - 0.6 * sun);
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Clouds, then soot and dust over the whole sky; the glowing air of the heat pulse (premultiplied alpha). */
const SKY = {
    vertex: SURFACE_VERT,
    fragment: /* glsl */`
${SURFACE_HEAD}
uniform sampler2D cloudMap;
uniform float soot;
uniform float sootReach;
uniform float pulse;
uniform float dim;
uniform float time;
uniform float front;
uniform float blur;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    vec3 V = normalize(cameraPosition - vWorld);
    float ndl = dot(N, sunDir);
    float sun = max(ndl, 0.0);
    // Close up, a few taps soften the map's texels.
    vec2 o = vec2(blur / 2048.0, blur / 1024.0);
    float c = texture2D(cloudMap, vUv).r * 0.4 + 0.15 * (texture2D(cloudMap, vUv + o).r
        + texture2D(cloudMap, vUv - o).r + texture2D(cloudMap, vUv + vec2(o.x, -o.y)).r
        + texture2D(cloudMap, vUv + vec2(-o.x, o.y)).r);
    vec3 P = normalize(vLocal);
    float al = cz_angle(P, impactDir);
    // The blast sweeps the clouds away.
    float cloudA = smoothstep(0.15, 0.85, c) * 0.9 * smoothstep(front * 0.75, front * 1.15 + 0.004, al);
    vec3 q = P * 3.0 + vec3(time * 0.01, 0.0, time * 0.013);
    float billow = cz_fbm(q) + 0.5 * cz_noise(q * 4.0);
    float reach = smoothstep(sootReach + 0.35, sootReach - 0.35, al + 0.5 * billow);
    float sootA = soot * reach * clamp(0.92 + 0.25 * billow, 0.0, 1.0);
    float a = clamp(cloudA * (1.0 - sootA) + sootA, 0.0, 0.985);
    vec3 cloudC = vec3(1.0) * (0.008 + 1.35 * sun * dim);
    vec3 sootC = vec3(0.12, 0.09, 0.068) * (0.015 + 1.1 * sun) * (0.8 + 0.4 * billow);
    vec3 color = mix(cloudC, sootC, sootA / max(a, 1e-3)) * a;
    // The heat pulse: re-entering ejecta heat the upper air everywhere, most near the impact and its antipode.
    float focus = 0.55 + 0.45 * exp(-cz_sq(al / 0.9)) + 0.6 * exp(-cz_sq((PI - al) / 0.7));
    float ndv = max(dot(N, V), 0.0);
    color += cz_bb(1300.0) * 0.75 * pulse * focus * (0.55 + 0.45 * billow) * (0.5 + 0.5 * (1.0 - ndv))
        * (0.3 + 0.7 * (1.0 - smoothstep(-0.1, 0.4, ndl)));
    gl_FragColor = vec4(color, a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The thin air at the limb: the glow falls off with the height of the line of sight over the ground (scale height of
 * the glow about 45 km); blue by day, red during the heat pulse, brown under the soot. The Earth is at the origin. */
const AIRGLOW = {
    vertex: SURFACE_VERT,
    fragment: /* glsl */`
${SURFACE_HEAD}
uniform vec3 airColor;
uniform float pulse;
uniform float strength;
void main() {
    #include <logdepthbuf_fragment>
    vec3 rd = normalize(vWorld - cameraPosition);
    float t0 = max(dot(-cameraPosition, rd), 0.0);
    vec3 c = cameraPosition + rd * t0;
    float b = length(c);
    float h = max(b - 1.0, 0.0);
    float glowH = exp(-h / 0.007) + 0.3 * exp(-h / 0.022);
    vec3 n = c / max(b, 1e-6);
    float ndl = dot(n, sunDir);
    float side = smoothstep(-0.25, 0.45, ndl);
    float dusk = exp(-cz_sq(ndl * 3.5));
    vec3 color = (airColor * side + vec3(0.9, 0.35, 0.08) * dusk * 0.5) * strength + cz_bb(1300.0) * pulse * 0.9;
    gl_FragColor = vec4(color * glowH * 0.9, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The asteroid: dark carbonaceous rock, its front face heated by the air. */
const ROCK = {
    vertex: SURFACE_VERT,
    fragment: /* glsl */`
${SURFACE_HEAD}
uniform vec3 flight;
uniform float heat;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    float sun = max(dot(N, sunDir), 0.0);
    vec3 q = vLocal * 3.0;
    float n = cz_fbm(q) + 0.4 * cz_noise(q * 6.0);
    float craters = smoothstep(0.32, 0.45, cz_noise(q * 2.2 + 3.0));
    vec3 albedo = vec3(0.075, 0.068, 0.06) * (0.75 + 0.7 * n) * (1.0 - 0.35 * craters);
    vec3 color = albedo * (0.004 + 1.8 * sun);
    float face = max(dot(N, flight), 0.0);
    float T = 1200.0 + 2400.0 * heat * face;
    color += cz_bb(T) * cz_glowOf(T) * heat * pow(face, 2.0) * 0.8;
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The glowing wake behind the asteroid in the air: hot plasma at the head, cooling smoke behind. */
const TRAIL = {
    vertex: /* glsl */`
varying vec3 vLocal;
varying vec3 vNormalV;
varying vec3 vView;
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv;
    vLocal = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vView = mv.xyz;
    // The tube is stretched along its axis: normals through the normal matrix, not the model matrix.
    vNormalV = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vLocal;
varying vec3 vNormalV;
varying vec3 vView;
varying vec2 vUv;
uniform float strength;
uniform float time;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
${HEAT}
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalV);
    vec3 V = normalize(-vView);
    float along = clamp(vUv.y, 0.0, 1.0);
    float edge = pow(abs(dot(N, V)), 1.3);
    float n = cz_noise(vec3(vLocal.x * 2.0, along * 14.0 - time * 2.5, vLocal.z * 2.0));
    float T = mix(12000.0, 1900.0, sqrt(along));
    float core = (exp(-along * 5.0) * 1.8 + 0.4 * exp(-along * 1.5)) * (1.0 - smoothstep(0.6, 1.0, along));
    vec3 color = cz_bb(T) * core * edge * (0.7 + 0.6 * n) * strength;
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The fireball over the crater: turbulent, white-hot at first, then a cooling red cloud. */
const FIREBALL = {
    vertex: SURFACE_VERT,
    fragment: /* glsl */`
${SURFACE_HEAD}
uniform float temp;
uniform float strength;
uniform float time;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormalW);
    vec3 V = normalize(cameraPosition - vWorld);
    float ndv = abs(dot(N, V));
    vec3 q = vLocal * 2.5 + vec3(0.0, -time * 0.25, 0.0);
    float n = cz_fbm(q) + 0.5 * cz_noise(q * 3.7);
    float T = temp * (0.62 + 0.6 * n);
    if (vLocal.y < 0.0) discard;
    float dens = smoothstep(0.0, 0.7, ndv) * clamp(0.2 + 1.7 * n, 0.0, 1.6) * smoothstep(0.0, 0.25, vLocal.y);
    vec3 color = cz_bb(T) * min(cz_glowOf(T), 3.0) * dens * strength;
    gl_FragColor = vec4(color, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Ejecta on ballistic orbits: launch, flight round the planet, re-entry as shooting stars. */
const EJECTA = {
    vertex: /* glsl */`
attribute vec4 orb;     // a, e, mean anomaly at launch, true anomaly at launch
attribute vec4 life;    // launch time, flight time, size, seed
attribute vec3 plane;   // unit vector along the ground towards which it flies
uniform float tNow;
uniform float mu;
uniform vec3 origin;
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
    if (dt <= 0.0 || dt > life.y + 25.0) { hide(); return; }
    float a = orb.x, e = orb.y;
    float n = sqrt(mu / (a * a * a));
    vec2 rn = cz_kepler(a, e, orb.z + n * min(dt, life.y));
    float th = mod(rn.y - orb.w, PI2);
    float r = max(rn.x, 1.0);
    vec3 v = r * (cos(th) * origin + sin(th) * plane);
    float left = life.y - dt;
    float h = r - 1.0;
    // Hot at launch, a faint cooling cloud in flight, a bright streak when it plunges back into the air.
    float launch = exp(-dt / 25.0);
    float entry = smoothstep(0.02, 0.004, h) * (left > 0.0 ? 1.0 : exp(-(dt - life.y) / 6.0)) * step(life.y * 0.5, dt);
    float T = 1500.0 + 2600.0 * max(launch, entry * 0.9);
    float bright = 0.12 + 2.2 * launch + 2.6 * entry;
    vec4 mv = modelViewMatrix * vec4(v, 1.0);
    float d = max(-mv.z, 1e-6);
    float size = life.z * (1.0 + 1.5 * entry);
    float px = size * pixel / d;
    float shown = clamp(px, 1.0, maxSize);
    vAlpha = gain * clamp(px / shown, 0.0, 1.0) * (px > maxSize ? maxSize / px : 1.0);
    vColor = cz_bb(T) * min(cz_glowOf(T), 3.0) * bright * 0.45;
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
    float g = exp(-r2 * 4.0) + 0.1 * exp(-r2 * 1.3);
    gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A lumpy body: a sphere with low hills and dents, the same for every pupil. */
function rockGeometry(detail) {
    // One vertex per corner (the icosahedron comes as separate triangles), so the normals come out smooth.
    const src = new THREE.IcosahedronGeometry(1, detail).attributes.position;
    const keys = new Map(), list = [], index = [];
    for (let i = 0; i < src.count; i++) {
        const key = src.getX(i).toFixed(5) + ',' + src.getY(i).toFixed(5) + ',' + src.getZ(i).toFixed(5);
        let k = keys.get(key);
        if (k === undefined) {
            k = list.length / 3;
            keys.set(key, k);
            list.push(src.getX(i), src.getY(i), src.getZ(i));
        }
        index.push(k);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(list, 3));
    g.setIndex(index);
    const pos = g.attributes.position, v = new THREE.Vector3();
    const rand = random(31), waves = [];
    for (let i = 0; i < 14; i++) {
        const d = new THREE.Vector3(gauss(rand), gauss(rand), gauss(rand)).normalize();
        waves.push([d, 1.2 + rand() * 4.5, rand() * 6.28, 0.12 / (1 + i * 0.35)]);
    }
    for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i).normalize();
        let r = 1;
        waves.forEach(([d, k, ph, amp]) => { r += amp * Math.sin(v.dot(d) * k + ph); });
        v.multiplyScalar(r);
        v.x *= 1.18;
        v.y *= 0.86;
        pos.setXYZ(i, v.x, v.y, v.z);
    }
    g.computeVertexNormals();
    return g;
}

export default class Impact {
    constructor(theatre) {
        this.th = theatre;
        this.duration = TIMELINE[TIMELINE.length - 1][0];
        this.unit = R_EARTH;
        this.bloom = 0.7;
        this.far = 2e4;
        this.near = 1e-7;
        // The impact point and its local frame at the moment of impact (the Earth's turn is zero then).
        const cl = Math.cos(LAT), sl = Math.sin(LAT);
        this.site = new THREE.Vector3(cl * Math.cos(LON), sl, -cl * Math.sin(LON));
        this.east = new THREE.Vector3(-Math.sin(LON), 0, -Math.cos(LON));
        this.north = new THREE.Vector3(-sl * Math.cos(LON), cl, sl * Math.sin(LON));
        // Coming from the north-east, 60° above the horizon.
        const sw = this.north.clone().add(this.east).normalize().negate();
        this.flight = sw.clone().multiplyScalar(Math.cos(ELEVATION)).addScaledVector(this.site, -Math.sin(ELEVATION));
        // The camera from the south-east and above: the wake is seen from the side, the impact point on the near
        // half of the globe.
        const nw = this.north.clone().sub(this.east).normalize();
        const dir = this.site.clone().multiplyScalar(0.88).addScaledVector(sw, 0.15).addScaledVector(nw, -0.45)
            .normalize();
        // Morning at the site: the Sun in the east, the globe lit three quarters as seen from the camera.
        const eastPerp = this.east.clone().addScaledVector(dir, -this.east.dot(dir)).normalize();
        this.sunDir = dir.clone().multiplyScalar(0.6).addScaledVector(eastPerp, 0.8).normalize();
        // While it falls the wake is seen from the side; after the impact the view turns to look down on the place.
        const up = this.site.clone().multiplyScalar(0.5).addScaledVector(sw, 0.866);
        this.dirA = up.multiplyScalar(0.62).addScaledVector(nw, -0.78).normalize();
        this.dirB = dir;
        // At first from behind and above, the planet beyond the rock.
        this.dir0 = this.flight.clone().multiplyScalar(-0.75).addScaledVector(nw, -0.55).addScaledVector(this.site, 0.2)
            .normalize();
        this.dirNow = new THREE.Vector3();
        this.camera = {log: -2.3, min: -3.0, max: 1.6, dir: this.dir0.toArray()};
        this.target = new THREE.Vector3();
        this.ast = new THREE.Vector3();
        this.siteW = new THREE.Vector3();
        this.soot = 0;
    }

    async build() {
        const th = this.th, scene = th.scene;
        const seg = byTier(th, [72, 128, 192]);
        this.table();
        scene.add(starfield(th, byTier(th, [1800, 2600, 3500]), 6000, 17));

        const common = {sunDir: {value: this.sunDir}, impactDir: {value: this.site}, time: th.u.time};
        this.eu = Object.assign({
            dayMap: {value: th.texture('earth_day', '#2c5a3a')}, specMap: {value: th.texture('earth_spec', '#000', true)},
            crater: {value: 0}, craterR: {value: CRATER}, heatLeft: {value: 1}, scar: {value: 1}, front: {value: 0}, ring: {value: 0}, scorch: {value: 0},
            fire: {value: 0}, fireReach: {value: 0}, snow: {value: 0}, dim: {value: 1}, detail: {value: 0}
        }, common);
        this.earth = new THREE.Mesh(new THREE.SphereGeometry(1, seg, seg / 2), new THREE.ShaderMaterial({
            vertexShader: EARTH.vertex, fragmentShader: EARTH.fragment, uniforms: this.eu
        }));
        scene.add(this.earth);
        this.su = Object.assign({
            cloudMap: {value: th.texture('earth_clouds', '#000', true)}, soot: {value: 0}, sootReach: {value: 0},
            pulse: {value: 0}, dim: {value: 1}, front: {value: 0}, blur: {value: 0}
        }, common);
        const skyMat = new THREE.ShaderMaterial({
            vertexShader: SKY.vertex, fragmentShader: SKY.fragment, uniforms: this.su, transparent: true,
            depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor,
            blendDst: THREE.OneMinusSrcAlphaFactor
        });
        this.sky = new THREE.Mesh(new THREE.SphereGeometry(1.0035, seg, seg / 2), skyMat);
        this.earth.add(this.sky);
        this.au = Object.assign({airColor: {value: new THREE.Color(0.3, 0.55, 1.0)}, pulse: {value: 0},
                                 strength: {value: 1}}, common);
        this.air = new THREE.Mesh(new THREE.SphereGeometry(1.06, seg, seg / 2), new THREE.ShaderMaterial({
            vertexShader: AIRGLOW.vertex, fragmentShader: AIRGLOW.fragment, uniforms: this.au, transparent: true,
            depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.BackSide
        }));
        this.earth.add(this.air);

        // The asteroid, its wake and the glow of the shock in front of it.
        this.ru = Object.assign({flight: {value: this.flight}, heat: {value: 0}}, common);
        this.rock = new THREE.Mesh(rockGeometry(byTier(th, [3, 4, 5])), new THREE.ShaderMaterial({
            vertexShader: ROCK.vertex, fragmentShader: ROCK.fragment, uniforms: this.ru
        }));
        this.rock.scale.setScalar(R_AST);
        scene.add(this.rock);
        this.tu = Object.assign({strength: {value: 0}}, common);
        const tube = new THREE.CylinderGeometry(1, 0.22, 1, 28, 24, true);
        tube.translate(0, 0.5, 0);
        this.trail = new THREE.Mesh(tube, new THREE.ShaderMaterial({
            vertexShader: TRAIL.vertex, fragmentShader: TRAIL.fragment, uniforms: this.tu, transparent: true,
            depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.trail.frustumCulled = false;
        // The tube's narrow end (y = 0) at the head, opening backwards along the path.
        this.trail.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), this.flight.clone().negate());
        scene.add(this.trail);
        this.shock = glow({value: 1}, '#dfe8ff', 1, 2.0);
        this.flash = glow({value: 1}, '#fff3e2', 1, 2.2);
        this.craterGlow = glow({value: 1}, '#ff9a50', 1, 2.0);
        // Seen over the curve of the ground, not cut by it.
        this.flash.material.depthTest = false;
        this.flash.renderOrder = 5;
        scene.add(this.shock, this.flash, this.craterGlow);

        this.fu = Object.assign({temp: {value: 6000}, strength: {value: 0}}, common);
        this.fireball = new THREE.Mesh(new THREE.SphereGeometry(1, 48, 24), new THREE.ShaderMaterial({
            vertexShader: FIREBALL.vertex, fragmentShader: FIREBALL.fragment, uniforms: this.fu, transparent: true,
            depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending
        }));
        this.fireball.renderOrder = 4;
        scene.add(this.fireball);

        this.makeEjecta();
    }

    /** The Earth's turn along the playback (capped so the days do not flicker), zero at the impact. */
    table() {
        const step = 0.01, n = Math.ceil(this.duration / step) + 2;
        this.spinT = new Float64Array(n);
        let spin = 0;
        for (let i = 0; i < n; i++) {
            this.spinT[i] = spin;
            const [, rate] = timeline(TIMELINE, i * step + step / 2);
            spin += OMEGA * Math.min(rate, CAP) * step;
        }
        const s0 = this.spinT[Math.round(14 / step)];
        for (let i = 0; i < n; i++) this.spinT[i] -= s0;
        this.step = step;
    }

    spinAt(p) {
        const s = Math.max(0, p / this.step), i = Math.min(Math.floor(s), this.spinT.length - 2), u = s - i;
        return this.spinT[i] + (this.spinT[i + 1] - this.spinT[i]) * u;
    }

    makeEjecta() {
        const th = this.th, rand = random(123);
        const N = byTier(th, [6000, 14000, 26000]);
        const orb = new Float32Array(N * 4), life = new Float32Array(N * 4), plane = new Float32Array(N * 3);
        // Downrange (south-west) gets more of the ejecta of an oblique impact.
        const down = Math.atan2(-1, -1);
        const dir = new THREE.Vector3();
        for (let i = 0; i < N; i++) {
            const az = rand() < 0.65 ? down + gauss(rand) * 1.0 : rand() * Math.PI * 2;
            dir.copy(this.east).multiplyScalar(Math.cos(az)).addScaledVector(this.north, Math.sin(az));
            const v = (1.2 + 9.2 * Math.pow(rand(), 0.7)) * KM;
            const g = (35 + 20 * rand()) * Math.PI / 180;
            const vt = v * Math.cos(g);
            const p = vt * vt / MU;
            const eps = v * v / 2 - MU;
            const a = -MU / (2 * eps);
            const e = Math.sqrt(Math.max(0, 1 - p / a));
            const nu = Math.acos(Math.max(-1, Math.min(1, (p - 1) / e)));
            const E = 2 * Math.atan2(Math.sqrt(1 - e) * Math.sin(nu / 2), Math.sqrt(1 + e) * Math.cos(nu / 2));
            const M = E - e * Math.sin(E);
            const flightTime = (2 * Math.PI - 2 * M) / Math.sqrt(MU / (a * a * a));
            const tL = Math.min(90, -12 * Math.log(1 - rand() * 0.999));
            orb.set([a, e, M, nu], i * 4);
            life.set([tL, flightTime, (4 + 9 * rand()) * KM, rand()], i * 4);
            plane.set([dir.x, dir.y, dir.z], i * 3);
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(N * 3), 3));
        g.setAttribute('orb', new THREE.BufferAttribute(orb, 4));
        g.setAttribute('life', new THREE.BufferAttribute(life, 4));
        g.setAttribute('plane', new THREE.BufferAttribute(plane, 3));
        this.ju = {tNow: {value: 0}, mu: {value: MU}, origin: {value: this.site}, pixel: th.u.pixel,
                   maxSize: {value: 18}, gain: {value: byTier(th, [1.4, 1.0, 0.75])}};
        this.ejecta = new THREE.Points(g, new THREE.ShaderMaterial({
            vertexShader: EJECTA.vertex, fragmentShader: EJECTA.fragment, uniforms: this.ju, transparent: true,
            depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.ejecta.frustumCulled = false;
        this.ejecta.renderOrder = 3;
        th.scene.add(this.ejecta);
    }

    update(p) {
        const [t] = timeline(TIMELINE, p);
        this.t = t;
        const lt = Math.log10(Math.max(t, 1));
        const after = t > 0;
        const spin = this.spinAt(p);
        this.earth.rotation.y = spin;
        this.siteW.copy(this.site).applyAxisAngle(THREE.Object3D.DEFAULT_UP, spin);
        const cam = this.th.engine.camera;
        const camD = cam.position.length();

        // The asteroid on its straight path; the air glows around it in the last hundred kilometres.
        this.ast.copy(this.site).addScaledVector(this.flight, V_AST * Math.min(t, 0));
        const alt = this.ast.length() - 1;
        const air = after ? 0 : Math.pow(smooth(AIR, 8 * KM, alt), 0.9);
        this.rock.visible = !after;
        this.rock.position.copy(this.ast);
        this.rock.rotation.set(0.4 + t * 0.0021, 1.1 + t * 0.0013, 0.2);
        this.ru.heat.value = air;
        const fade = after ? Math.exp(-t / 3) : 1;
        const travelled = Math.max(0, Math.min((AIR - Math.max(alt, 0)) / Math.sin(ELEVATION), 160 * KM));
        this.trail.visible = travelled > 1e-4 && fade > 0.01;
        this.trail.position.copy(this.ast);
        const wide = R_AST * (1.6 + 2.2 * air) * (after ? 1 + 2 * smooth(0, 3, t) : 1);
        this.trail.scale.set(wide, Math.max(travelled, 1e-4), wide);
        this.tu.strength.value = (0.4 + 2.2 * air) * fade * smooth(0, 6 * KM, travelled);
        this.shock.visible = !after && air > 1e-3;
        this.shock.position.copy(this.ast).addScaledVector(this.flight, R_AST * 0.8);
        this.shock.scale.setScalar(R_AST * (3 + 9 * air));
        this.shock.material.uniforms.intensity.value = 2.0 * air;

        // Flash, fireball, glowing crater.
        const fl = after ? Math.exp(-t / 5) * smooth(0, 0.4, t) : 0;
        this.flash.visible = fl > 1e-3;
        this.flash.position.copy(this.siteW).multiplyScalar(1.002);
        const near = cam.position.distanceTo(this.siteW);
        this.flash.scale.setScalar(Math.min(0.35, near * (0.12 + 0.3 * smooth(0, 6, t))));
        this.flash.material.uniforms.intensity.value = 1.8 * fl;
        const fb = after ? Math.exp(-t / 220) * smooth(0, 0.6, t) : 0;
        this.fireball.visible = fb > 1e-3;
        this.fireball.position.copy(this.siteW);
        const R = 0.006 + 0.13 * (1 - Math.exp(-t / 110));
        this.fireball.quaternion.setFromUnitVectors(THREE.Object3D.DEFAULT_UP, this.siteW);
        this.fireball.scale.set(R, R * 0.75, R);
        this.fu.temp.value = 1700 + 4500 * Math.exp(-t / 40);
        this.fu.strength.value = fb * 0.3;
        this.eu.heatLeft.value = 1 - smooth(8.3, 9.6, lt);
        this.eu.scar.value = 1 - 0.7 * smooth(10, 12.5, lt);
        this.eu.crater.value = after ? 900 + 3200 * Math.exp(-t / 2500) + 900 * (1 - smooth(5.5, 8.5, lt)) : 0;
        const cg = after ? smooth(0, 1, t) * (0.35 * Math.exp(-t / 3000) + 0.12 * (1 - smooth(5.5, 7.8, lt))) : 0;
        this.craterGlow.visible = cg > 1e-3;
        this.craterGlow.position.copy(this.siteW).multiplyScalar(1.003);
        this.craterGlow.scale.setScalar(Math.max(0.03, camD * 0.03));
        this.craterGlow.material.uniforms.intensity.value = cg * (1 - this.soot * 0.8);
        this.bloom = 0.65 + 0.7 * fl;

        // The blast and the fires, the heat pulse, the soot, the winter.
        const D = 2600 * Math.pow(Math.max(t, 0) / (Math.max(t, 0) + 1800), 0.85);
        this.eu.front.value = D * KM;
        this.su.front.value = D * KM;
        this.eu.ring.value = after ? smooth(0.5, 4, t) * Math.exp(-t / 6000) : 0;
        this.eu.scorch.value = after ? smooth(0, 60, t) * (1 - smooth(10.5, 12.5, lt)) : 0;
        this.eu.fire.value = after ? smooth(2.6, 3.8, lt) * (1 - smooth(6.8, 7.6, lt)) : 0;
        this.eu.fireReach.value = Math.max(D * KM * 1.1, 3.4 * smooth(3.3, 4.4, lt));
        const pulse = after ? smooth(3.2, 3.7, lt) * (1 - smooth(4.0, 4.8, lt)) : 0;
        this.su.pulse.value = pulse;
        this.au.pulse.value = pulse;
        const soot = after ? smooth(3.7, 6.3, lt) * (1 - smooth(7.7, 8.7, lt)) : 0;
        this.soot = soot;
        this.su.soot.value = soot * 0.97;
        this.su.sootReach.value = 0.15 + 3.6 * smooth(3.6, 6.2, lt);
        const dim = 1 - 0.88 * soot * smooth(4.5, 6.3, lt);
        this.eu.dim.value = dim;
        this.su.dim.value = dim;
        this.au.strength.value = 0.25 + 0.75 * dim;
        this.au.airColor.value.setRGB(0.3 + 0.05 * soot, 0.55 - 0.33 * soot, 1.0 - 0.88 * soot);
        this.eu.snow.value = after ? 0.55 * smooth(6.8, 7.4, lt) * (1 - smooth(8.3, 9.0, lt)) : 0;
        this.ju.tNow.value = t;
        this.eu.detail.value = smooth(0.5, 0.08, camD - 1);
        this.su.blur.value = 1.2 * smooth(0.8, 0.1, camD - 1);

        // Camera: follows the asteroid in, then the impact point, then the whole planet. The view turns by itself
        // until the pupil turns it.
        const eng = this.th.engine;
        if (!this.turned && this.lastDir && eng.dir.distanceToSquared(this.lastDir) > 1e-9) this.turned = true;
        if (!this.turned) {
            this.dirNow.copy(this.dir0).lerp(this.dirA, smooth(2.5, 8.5, p)).lerp(this.dirB, smooth(15.5, 25, p))
                .normalize();
            eng.dir.copy(this.dirNow);
            this.lastDir = (this.lastDir || new THREE.Vector3()).copy(this.dirNow);
        }
        if (!after) this.target.copy(this.ast);
        else this.target.copy(this.siteW).multiplyScalar(1 - smooth(22.5, 28.5, p));
        return this.target;
    }

    autoLog(p) {
        const globe = fitLog(this.th, 1.18);
        if (p < 9) return -2.3 + 0.95 * smooth(0.5, 8.5, p);
        if (p < 14) return -1.35 + 0.45 * smooth(9, 13.5, p);
        if (p < 21) return -0.9 + 0.4 * smooth(15.5, 21, p);
        return -0.5 + (globe + 0.5) * smooth(21, 28, p);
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
        if (p < 14) {
            out.push({pos: this.ast, text: ky ? 'астероид' : 'астероид'});
            if (p > 6) out.push({pos: this.siteW, text: 'Юкатан'});
        } else if (p < 40) out.push({pos: this.siteW, text: 'Чиксулуб'});
        return out;
    }
}
