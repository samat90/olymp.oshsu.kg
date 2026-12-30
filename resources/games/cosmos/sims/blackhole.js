/* «Код Вселенной», scenario: a black hole. Units: the Schwarzschild radius rs = 2GM/c² (the radius of the horizon).
 *
 * Every pixel follows its ray of light back from the camera through the curved space of a Schwarzschild hole. In
 * flat coordinates the path of a photon obeys a = −1.5 · h² · x / r⁵ (h = |x × v|, rs = 1), which gives exactly the
 * orbit equation u'' + u = 1.5 u² of general relativity: rays that come closer than 2.6 rs fall in (the shadow), rays
 * near 1.5 rs circle the hole (the photon ring), the rest escape bent and show the sky lensed around the hole. Far
 * from the hole the weak-field deflection (2 rs / b in total) is added analytically.
 *
 * The thin accretion disc lies in the plane y = 0 from the innermost stable orbit (3 rs) outwards. Its temperature
 * follows a Novikov–Thorne-like profile T ∝ r^−3/4 (1 − √(3/r))^1/4; the gas moves on circular orbits with
 * β = √(0.5 / (r − 1)), so its light is shifted by g = √(1 − 1/r) / (γ (1 − β·n)) (gravitational redshift and
 * Doppler shift) and beamed (∝ g³); the colour is the blackbody colour of the shifted temperature. Streaks of hot
 * gas turn with the Keplerian angular speed Ω = √0.5 · r^−3/2.
 */
import * as THREE from 'three';
import {MATH, CLIP, NOISE} from '../shaders.js';
import {line} from '../level.js';
import {keyed, stageAt, byTier} from '../theatre.js';

const C = 2.99792458e8;
const RS_SGR = 1.27e10;          // m: Sgr A*, 4.3 million solar masses
const RS_M87 = 1.92e13;          // m: M87*, 6.5 billion solar masses
const TAU_RATE = 7.7;            // rs/c of the hole's own time per playback second (the inner edge turns in 6 s)
const MERCURY = 5.79e10 / RS_SGR;
const EARTH = 1.496e11 / RS_SGR;

export const BH = {
    vertex: /* glsl */`
varying vec3 vDir;
uniform float farR;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    // A box round the eye: only the turn of the camera matters, every pixel gets the direction of its ray.
    vDir = position;
    gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * position * farR, 1.0);
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vDir;
uniform sampler2D map;
uniform float hasMap;
uniform mat3 toGal;
uniform float skyGain;
uniform float starGain;
uniform float steps;
uniform float stepK;
uniform float edge;
uniform float discGain;
uniform float discIn;
uniform float discOut;
uniform float discTime;
uniform float tPeak;
uniform float discPow;
uniform float jetGain;
uniform vec3 halo;
uniform float haloR;
#ifdef EYE
// In the model (not the scenario): the eye and the turn into the hole's own axes are given, and the panorama is
// drawn only as far as the hole covers what lies behind it.
uniform vec3 eye;
uniform mat3 toHole;
uniform float cover;
#endif
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}

// Planck's law at 610, 550 and 465 nm, white at 6500 K, brightest channel = 1.
vec3 cz_planck(float T) {
    vec3 lam = vec3(0.61, 0.55, 0.465);
    vec3 x = vec3(14388.0) / (lam * max(T, 300.0));
    vec3 x0 = vec3(14388.0) / (lam * 6500.0);
    vec3 b = (exp(x0) - 1.0) / (exp(min(x, vec3(80.0))) - 1.0);
    return b / max(max(b.r, b.g), max(b.b, 1e-12));
}

// The deflection a ray at x going along v (unit) still gets from here to infinity in the weak field; pc is the point
// of the straight line nearest to the hole.
float cz_tail(vec3 x, vec3 v, out vec3 pc) {
    float s = dot(x, v);
    pc = x - s * v;
    float b = max(length(pc), 1e-3);
    float r = max(length(x), 1e-3);
    // First order 2 rs / b in all, with the higher orders of the full deflection 2/b + 15π/16 / b² + 16/3 / b³.
    return (1.0 - s * (2.0 * s * s + 3.0 * b * b) / (2.0 * r * r * r)) / b * (1.0 + 1.4726 / b + 2.6667 / (b * b));
}

vec3 cz_bend(vec3 v, vec3 pc, float a) {
    float b = length(pc);
    return b > 1e-4 ? normalize(v - a * pc / b) : v;
}

// Streaks of the disc: noise in polar coordinates carried round with the Keplerian speed. Two layers take turns so
// the shear never winds a pattern up for longer than one cycle.
float cz_streaks(float r, float phi) {
    float om = 0.70710678 * pow(max(r, 1.0), -1.5);
    float t = discTime / 40.0;
    float s = 0.0, w2 = 0.0;
    for (int k = 0; k < 2; k++) {
        float tk = t + 0.5 * float(k);
        float ph = fract(tk);
        float cyc = floor(tk) * 7.31 + float(k) * 3.7;
        float w = 1.0 - abs(2.0 * ph - 1.0);
        float ang = phi - om * ph * 40.0;
        vec2 cs = vec2(cos(ang), sin(ang));
        float n = cz_noise(vec3(cs * 2.6, r * 1.5 + cyc));
        n += 0.5 * cz_noise(vec3(cs * 7.0, r * 4.4 - cyc));
#if QUALITY > 0
        n += 0.28 * cz_noise(vec3(cs * 17.0, r * 10.0 + cyc));
#endif
#if QUALITY > 1
        n += 0.15 * cz_noise(vec3(cs * 37.0, r * 23.0 - cyc));
#endif
        s += w * n;
        w2 += w * w;
    }
    return s / sqrt(max(w2, 1e-3));
}

// Light and opacity of the disc where the ray (going along d, away from the eye) crosses it at c.
vec4 cz_disc(vec3 c, vec3 d) {
    float r = length(c.xz);
    if (r < discIn || r > discOut * 1.2) return vec4(0.0);
    float phi = cz_atan(c.z, c.x);
    float rmax = 1.3611 * discIn;
    float f = pow(r, -0.75) * pow(max(1.0 - sqrt(discIn / r), 1e-6), 0.25) / (pow(rmax, -0.75) * 0.6148);
    float beta = sqrt(0.5 / max(r - 1.0, 0.5));
    float gam = inversesqrt(max(1.0 - beta * beta, 1e-4));
    vec3 vel = vec3(-c.z, 0.0, c.x) / max(r, 1e-3);
    float g = sqrt(max(1.0 - 1.0 / r, 0.0)) / (gam * (1.0 - beta * dot(vel, -d)));
    float n = cz_streaks(r, phi);
    float shape = smoothstep(discIn, discIn * 1.12, r) * smoothstep(discOut * 1.2, discOut * 0.7, r);
    float dens = shape * clamp(0.88 + 0.7 * n, 0.08, 1.3);
    float T = tPeak * f * g * (0.92 + 0.16 * n);
    float bright = discGain * pow(max(f, 1e-4), discPow) * g * g * g * (0.35 + 1.3 * max(n + 0.2, 0.0));
    vec3 light = cz_planck(T) * bright * 1.5;
    return vec4(light, 1.0 - exp(-3.5 * max(dens, 0.0)));
}

vec3 cz_stars(vec3 d, float k, float rate) {
    vec3 p = d * k;
    vec3 c = floor(p);
    vec3 h = cz_hash(c) * 0.5 + 0.5;
    vec3 sp = c + 0.2 + 0.6 * h;
    float pix = max(length(fwidth(p)), 1e-4);
    float size = max(0.07, pix * 0.8);
    float dist = length(p - sp);
    float on = step(1.0 - rate, h.x);
    float core = exp(-cz_sq(dist / size) * 2.0) * cz_sq(0.07 / size);
    vec3 tint = mix(vec3(1.0, 0.75, 0.5), vec3(0.75, 0.85, 1.0), h.z);
    return tint * core * on * (0.25 + 1.5 * h.y * h.y);
}

vec3 cz_sky(vec3 d) {
    vec3 g = toGal * d;
    float l = cz_atan(g.y, g.x);
    float b = asin(clamp(g.z, -1.0, 1.0));
    vec2 uv = vec2(fract(0.5 - l / 6.2831853), 0.5 + b / 3.14159265);
    vec2 dx = dFdx(uv), dy = dFdy(uv);
    dx.x -= floor(dx.x + 0.5);
    dy.x -= floor(dy.x + 0.5);
    vec3 c = textureGrad(map, uv, dx, dy).rgb;
    if (hasMap < 0.5) {
        float centre = exp(-cz_sq(l / 1.2));
        c = mix(vec3(0.5, 0.55, 0.7), vec3(1.0, 0.8, 0.55), centre) * exp(-cz_sq(b / (0.1 + 0.1 * centre))) * 0.3;
    }
    c += (cz_stars(d, 90.0, 0.08) + cz_stars(d, 260.0, 0.05) * 0.6) * starGain;
    return c * skyGain;
}

void main() {
    #include <logdepthbuf_fragment>
    vec3 v = normalize(vDir);
    vec3 x = cameraPosition;
#ifdef EYE
    v = normalize(toHole * v);
    x = eye;
#endif
    vec3 col = vec3(0.0);
    // Light scattered round the hole (a flare): by the impact parameter, so it never covers the shadow.
    float bImp = length(cross(x, v));
    float trans = 1.0;
    float lost = 0.0;
    vec3 pc;
    float r = length(x);
    bool march = true;
    if (r > edge) {
        // From afar only the weak bending until the ray comes within the edge of the marching zone.
        float s = dot(x, v);
        pc = x - s * v;
        float b = length(pc);
        if (s >= 0.0 || b >= edge) {
            float a = cz_tail(x, v, pc);
            v = cz_bend(v, pc, a);
            march = false;
        } else {
            vec3 xe = pc - sqrt(edge * edge - b * b) * v;
            vec3 q;
            float a = cz_tail(x, v, q) - cz_tail(xe, v, q);
            v = cz_bend(v, pc, a);
            x = xe;
        }
    }
    if (march) {
        vec3 L = cross(x, v);
        float h2 = dot(L, L);
        for (int i = 0; i < MAXSTEPS; i++) {
            if (float(i) >= steps) break;
            r = length(x);
            float dt = stepK * r * clamp(r - 0.6, 0.35, 1.0);
            float r5 = r * r * r * r * r;
            vec3 vh = v - (0.75 * dt * h2 / r5) * x;
            vec3 xn = x + dt * vh;
            float rn = max(length(xn), 1e-3);
            float rn5 = rn * rn * rn * rn * rn;
            v = vh - (0.75 * dt * h2 / rn5) * xn;
            if (jetGain > 0.0) {
                // Faint jets along the axis of the spin.
                float ay = abs(xn.y);
                float w = 0.3 + 0.09 * ay;
                float jet = exp(-dot(xn.xz, xn.xz) / (w * w)) * smoothstep(1.5, 4.0, ay) * exp(-ay / 45.0) / w;
                col += trans * jetGain * vec3(0.45, 0.62, 1.0) * jet * dt;
            }
            if (x.y * xn.y < 0.0 && discGain > 0.0) {
                vec3 c = mix(x, xn, x.y / (x.y - xn.y));
                vec4 e = cz_disc(c, normalize(vh));
                col += trans * e.rgb * e.a;
                trans *= 1.0 - e.a;
            }
            x = xn;
            if (rn < 1.0) { lost = 1.0; break; }
            if (rn > edge && dot(x, v) > 0.0) break;
            if (trans < 0.02) break;
        }
        v = normalize(v);
        if (length(x) >= edge) {
            float a = cz_tail(x, v, pc);
            v = cz_bend(v, pc, a);
        }
    }
#ifdef EYE
    if (cover > 0.0) col += trans * (1.0 - lost) * cover * cz_sky(v);
    gl_FragColor = vec4(col, max(cover, max(lost, 1.0 - trans)));
#else
    col += trans * (1.0 - lost) * cz_sky(v);
    col += (1.0 - lost) * halo * exp(-max(bImp - 2.6, 0.0) / haloR) * smoothstep(2.4, 3.4, bImp);
    gl_FragColor = vec4(col, 1.0);
#endif
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The hole: a box round the camera with the ray-marching shader. opts: {tPeak, discPow, discOut, skyGain}. */
export function blackHole(th, opts) {
    opts = opts || {};
    const sky = th.texture('sky', '#000');
    // The panorama in galactic coordinates: the bright centre of the Milky Way a little to the side behind the hole,
    // its band tilted across the view.
    const A = new THREE.Vector3(0.75, -0.1, -1).normalize();
    const B = new THREE.Vector3(0.42, 1, 0).normalize();
    B.addScaledVector(A, -B.dot(A)).normalize();
    const Cv = new THREE.Vector3().crossVectors(B, A);
    const toGal = new THREE.Matrix3().set(A.x, A.y, A.z, Cv.x, Cv.y, Cv.z, B.x, B.y, B.z);
    const tier = th.tier;
    const u = {
        map: {value: sky}, hasMap: {value: 0}, toGal: {value: toGal},
        skyGain: {value: opts.skyGain || 0.5}, starGain: {value: 1},
        steps: {value: byTier(th, [56, 90, 120])}, stepK: {value: byTier(th, [0.15, 0.095, 0.07])},
        edge: {value: 12}, discGain: {value: 1}, discIn: {value: 3}, discOut: {value: opts.discOut || 16},
        discTime: {value: 0}, tPeak: {value: opts.tPeak || 4000}, discPow: {value: opts.discPow || 3.5},
        jetGain: {value: 0}, farR: {value: 100}, halo: {value: new THREE.Color(0, 0, 0)}, haloR: {value: 20}
    };
    const mat = new THREE.ShaderMaterial({
        vertexShader: BH.vertex, fragmentShader: BH.fragment, uniforms: u,
        defines: {MAXSTEPS: byTier(th, [56, 90, 120]), QUALITY: {low: 0, medium: 1, high: 2}[tier] || 0},
        side: THREE.DoubleSide, depthWrite: false, depthTest: false
    });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2), mat);
    mesh.frustumCulled = false;
    mesh.renderOrder = -10;
    return {
        mesh, u,
        /** Each frame: the texture may have come, the box must stay inside the far plane. */
        frame(engine) {
            u.hasMap.value = sky.userData.loaded ? 1 : 0;
            u.farR.value = Math.pow(10, engine.logD) * 50;
            // March only near the hole and the disc; farther out the weak-field bending is added analytically.
            u.edge.value = u.discGain.value > 0 ? Math.max(16, u.discOut.value * 1.2 + 3) : 16;
        }
    };
}

// Playback seconds where the captions change.
const STARTS = [0, 9, 19, 28, 40, 50, 59, 67];
const DURATION = 77;
const LOG = [[0, 2.65], [7, 2.45], [17, 1.8], [25, 1.4], [37, 1.42], [46, 1.52], [55, 1.02], [61, 1.62], [71, 1.6],
             [77, 1.66]];
const EL = [[0, 5], [18, 4], [27, 3], [38, 6], [45, 64], [50, 62], [56, 13], [62, 55], [67, 55], [73, 17]];
const AZ = [[0, -8], [18, 10], [27, 0], [40, 14], [50, 40], [58, 50], [67, 70], [77, 90]];
const DISC = [[0, 0], [27, 0], [32, 1]];
const JETS = [[0, 0], [68, 0], [72, 1]];
const ORBITS = [[0, 0], [58, 0], [61, 1], [66, 1], [68.5, 0]];

export const stages = [
    {ru: 'Чёрная дыра — место, откуда не вырывается даже свет. Издалека её не видно: заметно лишь, как она ' +
         'искривляет лучи звёзд.',
     ky: 'Кара тешик — андан жарык да чыга албаган жер. Алыстан ал көрүнбөйт: жылдыздардын нурун ийгени гана ' +
         'байкалат.'},
    {ru: 'Гравитационная линза: свет огибает дыру, и небо вокруг неё искажается. Звезда точно позади дыры видна ' +
         'как кольцо Эйнштейна.',
     ky: 'Тартылуу линзасы: жарык тешикти айланып өтүп, анын тегерегиндеги асман бузулуп көрүнөт. Тешиктин так ' +
         'артындагы жылдыз Эйнштейн шакеги болуп көрүнөт.'},
    {ru: 'Тень дыры в 2,6 раза шире её горизонта. На расстоянии 1,5 радиуса свет может кружить вокруг дыры — это ' +
         'фотонное кольцо.',
     ky: 'Тешиктин көлөкөсү горизонтунан 2,6 эсе кенен. 1,5 радиус аралыкта жарык тешикти айланып учушу мүмкүн — ' +
         'бул фотон шакеги.'},
    {ru: 'Падающий газ закручивается в диск и раскаляется до миллионов градусов. Свет дальней части диска огибает ' +
         'дыру, поэтому диск виден и над ней, и под ней.',
     ky: 'Кулап жаткан газ дискке айланып, миллиондогон градуска чейин ысыйт. Дисктин алыскы бөлүгүнүн жарыгы ' +
         'тешикти айланып өтөт, ошондуктан диск анын үстүнөн да, астынан да көрүнөт.'},
    {ru: 'Газ у внутреннего края диска летит со скоростью до половины скорости света. Ближе 3 радиусов ' +
         'устойчивых орбит нет: отсюда газ падает в дыру.',
     ky: 'Дисктин ички четиндеги газ жарыктын ылдамдыгынын жарымына чейин учат. 3 радиустан жакын туруктуу орбита ' +
         'жок: бул жерден газ тешикке кулайт.'},
    {ru: 'Горизонт событий — граница без возврата. Для далёкого наблюдателя время у горизонта замедляется почти до ' +
         'остановки, а свет краснеет.',
     ky: 'Окуялар горизонту — кайтып келбес чек. Алыстагы байкоочу үчүн горизонттун жанында убакыт дээрлик ' +
         'токтогонго чейин жайлайт, жарык кызарат.'},
    {ru: 'В центре нашей Галактики — Стрелец A*: 4,3 млн масс Солнца. Радиус горизонта 12,7 млн км — он поместился ' +
         'бы внутри орбиты Меркурия.',
     ky: 'Биздин Галактиканын борборунда — Жаа A*: Күндүн 4,3 млн массасы. Горизонттун радиусу 12,7 млн км — ал ' +
         'Меркурийдин орбитасынын ичине батып калмак.'},
    {ru: 'M87* в 1500 раз массивнее: 6,5 млрд масс Солнца, из неё бьют струи газа. Её тень — первый снимок чёрной ' +
         'дыры (телескоп EHT, 2019).',
     ky: 'M87* 1500 эсе массалуураак: Күндүн 6,5 млрд массасы, андан газ агымдары атылат. Анын көлөкөсү — кара ' +
         'тешиктин биринчи сүрөтү (EHT телескобу, 2019).'}
];

export const note = {
    ru: 'Пути лучей точно рассчитаны по теории относительности. Цвета диска условно сдвинуты в видимый свет.',
    ky: 'Нурлардын жолу салыштырмалуулук теориясы боюнча так эсептелген. Дисктин түстөрү шарттуу түрдө көрүнгөн ' +
        'жарыкка жылдырылган.'
};

export default class BlackHole {
    constructor(theatre) {
        this.th = theatre;
        this.duration = DURATION;
        this.camera = {log: 2.65, min: 0.62, max: 3.4, dir: [-0.14, 0.09, 0.99]};
        this.bloom = 0.85;
        this.unit = RS_SGR;
        this.dir = new THREE.Vector3();
        this.wrote = null;
        this.target = new THREE.Vector3();
        this.top = new THREE.Vector3(0, 3.2, 0);
    }

    async build() {
        const th = this.th;
        this.hole = blackHole(th, {});
        th.scene.add(this.hole.mesh);
        // The orbits of Mercury and the Earth round the Sun, to the scale of Sgr A*.
        this.orbitFade = {value: 0};
        const ring = (radius) => {
            const pts = [];
            for (let i = 0; i < 160; i++) {
                const a = i / 160 * Math.PI * 2;
                pts.push(new THREE.Vector3(Math.cos(a) * radius, 0, Math.sin(a) * radius));
            }
            const l = line(pts, this.orbitFade, '#9fc4ff', 0.75, true);
            l.material.depthTest = false;
            l.frustumCulled = false;
            l.renderOrder = 5;
            th.scene.add(l);
            return l;
        };
        ring(MERCURY);
        ring(EARTH);
        this.mercuryAt = new THREE.Vector3(Math.cos(2.2) * MERCURY, 0, Math.sin(2.2) * MERCURY);
        this.earthAt = new THREE.Vector3(Math.cos(2.0) * EARTH, 0, Math.sin(2.0) * EARTH);
    }

    tau(p) { return p * TAU_RATE; }

    /** Seconds of the hole's own time: Sgr A* until the last stage, then the same motion 1500 times slower. */
    seconds(p) {
        const p0 = STARTS[7];
        const a = Math.min(p, p0) * TAU_RATE * RS_SGR / C;
        return p <= p0 ? a : a + (p - p0) * TAU_RATE * RS_M87 / C;
    }

    update(p) {
        const u = this.hole.u, e = this.th.engine;
        u.discTime.value = this.tau(p);
        u.discGain.value = keyed(DISC, p);
        u.jetGain.value = 0.05 * keyed(JETS, p);
        u.starGain.value = 1;
        this.orbitFade.value = keyed(ORBITS, p);
        this.unit = p >= STARTS[7] ? RS_M87 : RS_SGR;
        this.hole.frame(e);
        // The tour of the camera, until the pupil turns it.
        if (this.wrote && e.dir.distanceToSquared(this.wrote) > 1e-8) this.turned = true;
        if (!this.turned) {
            const el = keyed(EL, p) * Math.PI / 180, az = keyed(AZ, p) * Math.PI / 180;
            this.dir.set(Math.cos(el) * Math.sin(az), Math.sin(el), Math.cos(el) * Math.cos(az));
            e.dir.copy(this.dir);
            this.wrote = this.wrote || new THREE.Vector3();
            this.wrote.copy(this.dir);
        }
        return this.target.set(0, 0, 0);
    }

    autoLog(p) {
        // A phone held upright sees less across: step back a little.
        const e = this.th.engine, aspect = e.width && e.height ? e.width / e.height : 1.6;
        return keyed(LOG, p) + 0.5 * Math.max(0, -Math.log10(aspect));
    }

    clock(p) { return '+' + this.th.span(this.seconds(p)); }

    rate(speed, p) {
        const rs = p >= STARTS[7] ? RS_M87 : RS_SGR;
        return this.th.perSecond(this.th.span(TAU_RATE * rs / C * speed));
    }

    stage(p) { return stageAt(STARTS, p); }

    labels(p) {
        const ky = this.th.lang === 'ky', out = [];
        if (this.orbitFade.value > 0.5) {
            out.push({pos: this.mercuryAt, text: ky ? 'Меркурийдин орбитасы' : 'орбита Меркурия'});
            out.push({pos: this.earthAt, text: ky ? 'Жердин орбитасы' : 'орбита Земли'});
        }
        if (p >= STARTS[6] + 0.5 && p < STARTS[7] - 1) out.push({pos: this.top, text: ky ? 'Жаа A*' : 'Стрелец A*'});
        if (p >= STARTS[7] + 1) out.push({pos: this.top, text: 'M87*'});
        return out;
    }
}
