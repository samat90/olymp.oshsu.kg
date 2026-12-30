/* Level 2: the Solar System (units: au). Planets on their real orbits (Astronomy Engine), turned as the real ones,
 * moons, rings, thousands of asteroids moved by Kepler's equation on the graphics card.
 */
import * as THREE from 'three';
import {Level, object, line, orient, astro, toView, glow, core} from './level.js';
import {PLANET, SUN, RINGS, CLIP} from './shaders.js';
import {lightUniforms} from './earth.js';

const A = window.Astronomy;
const KM_AU = 149597870.7;
const R_SUN = 696340 / KM_AU;
const J2000_JD = 2451545.0;

const PLANETS = [
    {en: 'Mercury', ru: 'Меркурий', ky: 'Меркурий', r: 2439.7, mass: 3.301e23, period: 87.969, a: 0.387,
     color: '#a39b94', tex: 'mercury', rim: [0, 0, 0, 0]},
    {en: 'Venus', ru: 'Венера', ky: 'Чолпон', r: 6051.8, mass: 4.867e24, period: 224.701, a: 0.723,
     color: '#ead8b0', tex: 'venus', rim: [1, 0.85, 0.6, 0.7]},
    {en: 'Earth', ru: 'Земля', ky: 'Жер', r: 6371, mass: 5.972e24, period: 365.256, a: 1.0,
     color: '#6fa8ff', tex: 'earth_day', rim: [0.3, 0.55, 1, 0.9]},
    {en: 'Mars', ru: 'Марс', ky: 'Марс', r: 3389.5, mass: 6.417e23, period: 686.98, a: 1.524,
     color: '#d0623a', tex: 'mars', rim: [1, 0.55, 0.35, 0.3]},
    {en: 'Jupiter', ru: 'Юпитер', ky: 'Юпитер', r: 69911, mass: 1.898e27, period: 4332.59, a: 5.203,
     color: '#dcbf98', tex: 'jupiter', rim: [0.95, 0.85, 0.7, 0.25]},
    {en: 'Saturn', ru: 'Сатурн', ky: 'Сатурн', r: 58232, mass: 5.683e26, period: 10759.22, a: 9.537,
     color: '#e6d3a3', tex: 'saturn', rim: [0.95, 0.88, 0.7, 0.25]},
    {en: 'Uranus', ru: 'Уран', ky: 'Уран', r: 25362, mass: 8.681e25, period: 30688.5, a: 19.19,
     color: '#a9dde6', tex: 'uranus', rim: [0.6, 0.9, 1, 0.5]},
    {en: 'Neptune', ru: 'Нептун', ky: 'Нептун', r: 24622, mass: 1.024e26, period: 60182, a: 30.07,
     color: '#5a7fe0', tex: 'neptune', rim: [0.45, 0.6, 1, 0.5]},
    {en: 'Pluto', ru: 'Плутон', ky: 'Плутон', r: 1188.3, mass: 1.303e22, period: 90560, a: 39.48,
     color: '#c8b49c', tex: 'pluto', rim: [0, 0, 0, 0], dwarf: true}
];

// Major moons, when data/moons.json is not there: [en, ru, planet, a km, period days, radius km, tint].
const MOONS = [
    ['Phobos', 'Фобос', 'Mars', 9376, 0.3189, 11.3, '#9a8c80'], ['Deimos', 'Деймос', 'Mars', 23463, 1.263, 6.2, '#a09080'],
    ['Io', 'Ио', 'Jupiter', 421700, 1.769, 1821.6, '#e6d27a'], ['Europa', 'Европа', 'Jupiter', 671034, 3.551, 1560.8, '#e8dccb'],
    ['Ganymede', 'Ганимед', 'Jupiter', 1070412, 7.155, 2634.1, '#b0a596'],
    ['Callisto', 'Каллисто', 'Jupiter', 1882709, 16.689, 2410.3, '#7c6f62'],
    ['Mimas', 'Мимас', 'Saturn', 185539, 0.942, 198.2, '#c8c8c8'], ['Enceladus', 'Энцелад', 'Saturn', 237948, 1.370, 252.1, '#f4f6f8'],
    ['Tethys', 'Тефия', 'Saturn', 294619, 1.888, 531.1, '#dcdcdc'], ['Dione', 'Диона', 'Saturn', 377396, 2.737, 561.4, '#d0d0d0'],
    ['Rhea', 'Рея', 'Saturn', 527108, 4.518, 763.8, '#cfcfcf'], ['Titan', 'Титан', 'Saturn', 1221870, 15.945, 2574.7, '#d9a85a'],
    ['Iapetus', 'Япет', 'Saturn', 3560820, 79.32, 734.5, '#9a8f80'],
    ['Miranda', 'Миранда', 'Uranus', 129390, 1.413, 235.8, '#b9b9b9'], ['Ariel', 'Ариэль', 'Uranus', 191020, 2.520, 578.9, '#c4c4c4'],
    ['Umbriel', 'Умбриэль', 'Uranus', 266000, 4.144, 584.7, '#8a8a8a'], ['Titania', 'Титания', 'Uranus', 435910, 8.706, 788.4, '#b8b2aa'],
    ['Oberon', 'Оберон', 'Uranus', 583520, 13.463, 761.4, '#a49b92'],
    ['Triton', 'Тритон', 'Neptune', 354759, -5.877, 1353.4, '#d8c9c2'], ['Charon', 'Харон', 'Pluto', 19591, 6.387, 606, '#a8a29a']
];

const GPU_KEPLER = /* glsl */`
attribute vec2 ae;
attribute vec3 angles;
attribute float m0;
attribute float bright;
uniform float days;
uniform float pixel;
uniform float fade;
uniform mat3 eclToScene;
varying vec3 vColor;
#include <common>
#include <logdepthbuf_pars_vertex>
void main() {
    float a = ae.x, e = ae.y;
    float n = 0.01720209895 / (a * sqrt(a));
    float M = mod(m0 + n * days, 6.2831853);
    float E = M + e * sin(M);
    for (int k = 0; k < 5; k++) E = E - (E - e * sin(E) - M) / (1.0 - e * cos(E));
    float xv = a * (cos(E) - e);
    float yv = a * sqrt(max(0.0, 1.0 - e * e)) * sin(E);
    float inc = angles.x, node = angles.y, peri = angles.z;
    float cO = cos(node), sO = sin(node), ci = cos(inc), si = sin(inc), cw = cos(peri), sw = sin(peri);
    vec3 p = vec3((cO * cw - sO * sw * ci) * xv + (-cO * sw - sO * cw * ci) * yv,
                  (sO * cw + cO * sw * ci) * xv + (-sO * sw + cO * cw * ci) * yv,
                  (sw * si) * xv + (cw * si) * yv);
    vec4 mv = modelViewMatrix * vec4(eclToScene * p, 1.0);
    vColor = (a > 30.0 ? vec3(0.55, 0.7, 1.0) : vec3(0.85, 0.75, 0.62)) * bright * fade;
    gl_PointSize = 1.7 * pixel;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const GPU_KEPLER_FRAG = /* glsl */`
varying vec3 vColor;
#include <common>
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    gl_FragColor = vec4(vColor * exp(-r2 * 3.0), 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`;

/** Ecliptic orbital elements (au, degrees) at julian day → equatorial position (array, au). */
export function kepler(el, jd) {
    const rad = Math.PI / 180;
    const n = 0.9856076686 / Math.pow(el.a, 1.5);
    const M = ((el.M + n * (jd - el.epoch)) % 360) * rad;
    const e = Math.min(el.e, 0.995);
    let E = M + e * Math.sin(M);
    for (let k = 0; k < 8; k++) E -= (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
    const xv = el.a * (Math.cos(E) - e), yv = el.a * Math.sqrt(1 - e * e) * Math.sin(E);
    const O = el.node * rad, i = el.i * rad, w = el.peri * rad;
    const cO = Math.cos(O), sO = Math.sin(O), ci = Math.cos(i), si = Math.sin(i), cw = Math.cos(w), sw = Math.sin(w);
    const ecl = [(cO * cw - sO * sw * ci) * xv + (-cO * sw - sO * cw * ci) * yv,
                 (sO * cw + cO * sw * ci) * xv + (-sO * sw + cO * cw * ci) * yv,
                 (sw * si) * xv + (cw * si) * yv];
    return core.eclToEq(ecl);
}

function julian(date) { return date.getTime() / 86400000 + 2440587.5; }

export class SolarLevel extends Level {
    constructor(engine, number) {
        super(engine, number);
        this.always = false;
        this.bodies = {};
        this.earthAt = NaN;
        this.earthCache = new THREE.Vector3();
        this.orbitTimes = {};
        this.orbitFade = {value: 1};
        this.objects.push(object(2, {id: 'sun', en: 'Sun', ru: 'Солнце', ky: 'Күн', kind: 'sun', radius: 696340e3,
                                     priority: 100, label: true,
                                     info: {mass: 1.989e30, radius: 696340, temp: 5772, period: 25.4},
                                     pos: (out) => out.set(0, 0, 0)}));
        PLANETS.forEach((p) => {
            const body = {spec: p, pos: new THREE.Vector3()};
            this.bodies[p.en] = body;
            const isEarth = p.en === 'Earth';
            this.objects.push(object(2, {
                id: isEarth ? 'earth-far' : p.en.toLowerCase(), en: p.en, ru: p.ru, ky: p.ky,
                kind: p.dwarf ? 'dwarf' : 'planet', radius: p.r * 1000, priority: p.dwarf ? 60 : 75, label: true,
                nosearch: isEarth, redirect: isEarth ? () => engine.find('Earth') : null,
                hidden: isEarth ? () => engine.weights[1] > 0.3 : null,
                info: {mass: p.mass, radius: p.r, period: p.period, a: p.a},
                pos: (out) => out.copy(body.pos)
            }));
        });
    }

    /** The Earth around the Sun now (au), for the chain of levels; cheap to call every frame. */
    earthPos(out) {
        const t = this.engine.date().getTime();
        if (t !== this.earthAt) {
            astro(A.HelioVector('Earth', A.MakeTime(new Date(t))), 1, this.earthCache);
            this.earthAt = t;
        }
        return out.copy(this.earthCache);
    }

    async build() {
        const e = this.engine;
        const seg = {low: 48, medium: 72, high: 96}[e.tier] || 72;
        // The Sun.
        this.sunUniforms = {time: {value: 0}, fade: this.fade, map: {value: e.texture('sun', '#ffcc66')},
                            hasMap: {value: 0}};
        this.sun = new THREE.Mesh(new THREE.SphereGeometry(R_SUN, seg, seg / 2), new THREE.ShaderMaterial({
            vertexShader: SUN.vertex, fragmentShader: SUN.fragment, uniforms: this.sunUniforms
        }));
        this.corona = glow(this.fade, '#ffc98a', 0.85, 3.4, true);
        this.corona.scale.setScalar(R_SUN * 5);
        this.farGlow = glow(this.fade, '#fff1d6', 3.0, 3.5);
        this.root.add(this.sun, this.corona, this.farGlow);

        // Planets.
        PLANETS.forEach((p) => {
            const b = this.bodies[p.en];
            const r = p.r / KM_AU;
            b.uniforms = Object.assign(lightUniforms(this.fade), {
                map: {value: e.texture(p.tex, p.color)}, tint: {value: new THREE.Color(1, 1, 1)},
                rimColor: {value: new THREE.Color(p.rim[0], p.rim[1], p.rim[2])}, rimStrength: {value: p.rim[3]},
                umbra: {value: new THREE.Color(0, 0, 0)}, ambient: {value: 0.003}
            });
            b.fade = {value: 1};
            b.uniforms.fade = b.fade;
            b.mesh = new THREE.Mesh(new THREE.SphereGeometry(r, seg, seg / 2), new THREE.ShaderMaterial({
                vertexShader: PLANET.vertex, fragmentShader: PLANET.fragment, uniforms: b.uniforms, transparent: true
            }));
            if (p.en === 'Jupiter' || p.en === 'Saturn') b.mesh.scale.y = p.en === 'Jupiter' ? 0.935 : 0.902;
            b.markFade = {value: 1};
            b.marker = glow(b.markFade, p.color, 1.4, 2.4);
            b.group = new THREE.Group();
            b.group.add(b.mesh);
            this.root.add(b.group, b.marker);
            if (p.en === 'Saturn') this.rings(b, r, e);
        });

        // The Moon seen from afar (the near view is level 1).
        const earth = this.bodies.Earth;
        this.moonFade = {value: 1};
        this.moonUniforms = Object.assign(lightUniforms(this.moonFade), {
            map: {value: e.texture('moon', '#8a8a8a')}, tint: {value: new THREE.Color(1, 1, 1)},
            rimColor: {value: new THREE.Color(0, 0, 0)}, rimStrength: {value: 0},
            umbra: {value: new THREE.Color(0.32, 0.07, 0.02)}, ambient: {value: 0.003}
        });
        this.moonMesh = new THREE.Mesh(new THREE.SphereGeometry(1737.4 / KM_AU, 32, 16), new THREE.ShaderMaterial({
            vertexShader: PLANET.vertex, fragmentShader: PLANET.fragment, uniforms: this.moonUniforms, transparent: true
        }));
        this.moonPos = new THREE.Vector3();
        this.root.add(this.moonMesh);
        earth.moonPos = this.moonPos;

        await this.moons(e);
        await this.small(e);
        this.engine.rebuildIndex();
    }

    rings(b, r, e) {
        const inner = 74500 / KM_AU, outer = 140220 / KM_AU;
        this.ringUniforms = {map: {value: e.texture('saturn_ring', '#b8a888')}, sunPos: {value: new THREE.Vector3()},
                             sunR: {value: R_SUN}, occ0: {value: new THREE.Vector3()}, occ0R: {value: r}, fade: b.fade,
                             inner: {value: inner}, outerR: {value: outer}};
        const ring = new THREE.Mesh(new THREE.RingGeometry(inner, outer, 160, 1), new THREE.ShaderMaterial({
            vertexShader: RINGS.vertex, fragmentShader: RINGS.fragment, uniforms: this.ringUniforms,
            transparent: true, depthWrite: false, side: THREE.DoubleSide
        }));
        ring.rotation.x = -Math.PI / 2;
        b.group.add(ring);
        b.ring = ring;
    }

    async moons(e) {
        let list = await e.data('moons.json');
        if (!Array.isArray(list) || !list.length) {
            list = MOONS.map((m) => ({en: m[0], ru: m[1], ky: m[1], planet: m[2], a: m[3], period: m[4], r: m[5],
                                       tint: m[6]}));
        }
        this.moonList = [];
        const geo = new THREE.SphereGeometry(1, 24, 12);
        list.forEach((m, i) => {
            if (m.planet === 'Earth' || !this.bodies[m.planet]) return;
            const fade = {value: 1};
            const uniforms = Object.assign(lightUniforms(fade), {
                map: {value: e.texture('moon', '#8a8a8a')}, tint: {value: new THREE.Color(m.tint || '#d0ccc4')},
                rimColor: {value: new THREE.Color(0, 0, 0)}, rimStrength: {value: 0},
                umbra: {value: new THREE.Color(0, 0, 0)}, ambient: {value: 0.003}
            });
            const mesh = new THREE.Mesh(geo, new THREE.ShaderMaterial({
                vertexShader: PLANET.vertex, fragmentShader: PLANET.fragment, uniforms: uniforms, transparent: true
            }));
            mesh.scale.setScalar(m.r / KM_AU);
            const item = {spec: m, mesh: mesh, uniforms: uniforms, fade: fade, pos: new THREE.Vector3(),
                          phase: (i * 2.399) % (Math.PI * 2)};
            this.root.add(mesh);
            this.moonList.push(item);
            this.objects.push(object(2, {
                id: 'moon:' + m.en, en: m.en, ru: m.ru, ky: m.ky || m.ru, kind: 'moon', radius: m.r * 1000,
                priority: 30 + Math.min(20, m.r / 130), label: true, labelFrom: m.a * 1000 * 60,
                info: {radius: m.r, period: Math.abs(m.period), planet: m.planet, a: m.a},
                pos: (out) => out.copy(item.pos)
            }));
        });
    }

    async small(e) {
        const [bin, meta] = await Promise.all([e.data('small.bin'), e.data('small.json')]);
        this.named = [];
        if (meta && Array.isArray(meta.named)) {
            meta.named.forEach((n) => {
                if (this.bodies[n.en]) return;
                const item = {spec: n, pos: new THREE.Vector3()};
                this.named.push(item);
                this.objects.push(object(2, {
                    id: 'small:' + n.en, en: n.en, ru: n.ru, ky: n.ky || n.ru, kind: n.kind || 'asteroid',
                    radius: (n.r || 1) * 1000, priority: n.kind === 'dwarf' ? 55 : 35, label: true,
                    labelFrom: n.a * 1.5e11 * 3,
                    info: {radius: n.r, a: n.a, e: n.e, period: 365.25 * Math.pow(n.a, 1.5)},
                    pos: (out) => out.copy(item.pos)
                }));
                item.mark = glow({value: 1}, n.kind === 'comet' ? '#9fe4ff' : '#cbb9a2', 0.9, 2.6);
                item.mark.material.uniforms.fade = this.fade;
                this.root.add(item.mark);
            });
        }
        if (!bin || !meta) return;
        const f = new Float32Array(bin), count = Math.floor(f.length / 7);
        const ae = new Float32Array(count * 2), angles = new Float32Array(count * 3);
        const m0 = new Float32Array(count), bright = new Float32Array(count), pos = new Float32Array(count * 3);
        const rad = Math.PI / 180;
        for (let i = 0; i < count; i++) {
            const o = i * 7;
            ae[i * 2] = f[o];
            ae[i * 2 + 1] = Math.min(0.99, f[o + 1]);
            angles[i * 3] = f[o + 2] * rad;
            angles[i * 3 + 1] = f[o + 3] * rad;
            angles[i * 3 + 2] = f[o + 4] * rad;
            m0[i] = f[o + 5] * rad;
            bright[i] = Math.max(0.12, Math.min(1, Math.pow(10, -0.2 * (f[o + 6] - 9))));
            pos[i * 3] = f[o];
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        g.setAttribute('ae', new THREE.BufferAttribute(ae, 2));
        g.setAttribute('angles', new THREE.BufferAttribute(angles, 3));
        g.setAttribute('m0', new THREE.BufferAttribute(m0, 1));
        g.setAttribute('bright', new THREE.BufferAttribute(bright, 1));
        const c = Math.cos(core.OBLIQUITY), s = Math.sin(core.OBLIQUITY);
        // Ecliptic → equatorial → scene axes.
        const m = new THREE.Matrix3().set(1, 0, 0, 0, s, c, 0, -c, s);
        this.smallUniforms = {days: {value: 0}, pixel: {value: 1}, fade: {value: 0}, eclToScene: {value: m}};
        this.smallEpoch = meta.epoch || J2000_JD;
        this.asteroids = new THREE.Points(g, new THREE.ShaderMaterial({
            vertexShader: GPU_KEPLER, fragmentShader: GPU_KEPLER_FRAG, uniforms: this.smallUniforms,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.asteroids.frustumCulled = false;
        this.root.add(this.asteroids);
    }

    orbit(name, period, fn, color, now) {
        const old = this.orbitTimes[name];
        if (old && Math.abs(now - old.t) < period * 86400000 * 0.03) return;
        if (old) {
            this.root.remove(old.line);
            old.line.geometry.dispose();
            old.line.material.dispose();
        }
        const points = [];
        const n = 220;
        for (let i = 0; i <= n; i++) points.push(fn(now + (i / n - 0.5) * period * 86400000));
        const l = line(points, this.orbitFade, color, 0.33, false);
        this.root.add(l);
        this.orbitTimes[name] = {t: now, line: l};
    }

    update(frame) {
        const e = this.engine, date = frame.date, time = A.MakeTime(date), now = date.getTime();
        const jd = julian(date);
        const camDist = (p) => p.distanceTo(frame.cam);
        const sunV = toView(e, frame, new THREE.Vector3(), new THREE.Vector3());
        const w1 = e.weights[1];
        const pxPerUnit = e.height / 2 / Math.tan(e.camera.fov * Math.PI / 360);

        this.sunUniforms.time.value = frame.time;
        const sunDist = camDist(new THREE.Vector3());
        this.farGlow.scale.setScalar(Math.max(R_SUN * 3, sunDist * 0.035));
        this.farGlow.material.uniforms.intensity.value = 2.4 * core.smooth(R_SUN * 60, R_SUN * 400, sunDist) + 0.3;
        this.corona.material.uniforms.time.value = frame.time;
        // A narrow view of an event (a transit, a conjunction): no glare over the Sun's disc, no orbits across it.
        this.farGlow.visible = this.corona.visible = !e.narrow;
        this.orbitFade.value = frame.w * core.smooth(9.6, 10.6, frame.logD) * (1 - 0.6 * w1) * (e.narrow ? 0 : 1);

        PLANETS.forEach((p) => {
            const b = this.bodies[p.en];
            astro(A.HelioVector(p.en, time), 1, b.pos);
            b.group.position.copy(b.pos);
            try { orient(b.group, A.RotationAxis(p.en, time)); } catch (err) { /* no axis model */ }
            const r = p.r / KM_AU, d = camDist(b.pos);
            const px = r / d * pxPerUnit;
            const isEarth = p.en === 'Earth';
            b.fade.value = frame.w * (isEarth ? 1 - w1 : 1);
            b.mesh.visible = px > 0.4 && b.fade.value > 0.01;
            b.marker.position.copy(b.pos);
            b.marker.scale.setScalar(Math.max(r * 2.5, d * 0.006));
            b.markFade.value = frame.w * (1 - core.smooth(2, 7, px)) * (isEarth ? 1 - w1 : 1) * 0.9 * (e.markersOff ? 0 : 1);
            const u = b.uniforms;
            // A transit: the night side of the planet against the Sun, no bright rim on a dot of a few pixels.
            u.rimStrength.value = e.markersOff ? 0 : p.rim[3];
            u.sunPos.value.copy(sunV);
            u.sunR.value = R_SUN;
            u.occ0R.value = 0;
            if (b.ring) {
                this.ringUniforms.sunPos.value.copy(sunV);
                toView(e, frame, b.pos, this.ringUniforms.occ0.value);
            }
            this.orbit(p.en, p.period, (t) => astro(A.HelioVector(p.en, A.MakeTime(new Date(t))), 1), p.color, now);
        });

        // The Moon (far view).
        const earth = this.bodies.Earth;
        astro(A.GeoMoon(time), 1, this.moonPos).add(earth.pos);
        this.moonMesh.position.copy(this.moonPos);
        orient(this.moonMesh, A.RotationAxis('Moon', time));
        this.moonFade.value = frame.w * (1 - w1);
        this.moonMesh.visible = this.moonFade.value > 0.01;
        this.moonUniforms.sunPos.value.copy(sunV);
        this.moonUniforms.sunR.value = R_SUN;
        toView(e, frame, earth.pos, this.moonUniforms.occ0.value);
        this.moonUniforms.occ0R.value = 6371 / KM_AU;
        earth.uniforms.occ0R.value = 1737.4 / KM_AU;
        toView(e, frame, this.moonPos, earth.uniforms.occ0.value);

        // Moons of the giants: in the planet's equator, round orbits.
        (this.moonList || []).forEach((m) => {
            const planet = this.bodies[m.spec.planet];
            const pole = new THREE.Vector3(0, 1, 0).applyQuaternion(planet.group.quaternion);
            const x = new THREE.Vector3(1, 0, 0).applyQuaternion(planet.group.quaternion);
            const z = new THREE.Vector3().crossVectors(x, pole);
            const a = m.spec.a / KM_AU;
            const ang = m.phase + 2 * Math.PI * (jd - 2451545) / m.spec.period;
            m.pos.copy(planet.pos).addScaledVector(x, a * Math.cos(ang)).addScaledVector(z, a * Math.sin(ang));
            m.mesh.position.copy(m.pos);
            const d = camDist(m.pos);
            m.fade.value = frame.w * core.smooth(a * 400, a * 60, d);
            m.mesh.visible = m.fade.value > 0.01 && (m.spec.r / KM_AU) / d * pxPerUnit > 0.3;
            m.uniforms.sunPos.value.copy(sunV);
            m.uniforms.sunR.value = R_SUN;
            toView(e, frame, planet.pos, m.uniforms.occ0.value);
            m.uniforms.occ0R.value = planet.spec.r / KM_AU;
        });

        (this.named || []).forEach((n) => {
            const v = kepler(n.spec, jd);
            n.pos.set(v[0], v[2], -v[1]);
            n.mark.position.copy(n.pos);
            n.mark.scale.setScalar(camDist(n.pos) * 0.004);
            if (n.spec.kind === 'comet' || n.spec.kind === 'dwarf') {
                const period = 365.25 * Math.pow(n.spec.a, 1.5);
                this.orbit('small:' + n.spec.en, period, (t) => {
                    const q = kepler(n.spec, t / 86400000 + 2440587.5);
                    return new THREE.Vector3(q[0], q[2], -q[1]);
                }, n.spec.kind === 'comet' ? '#7fdcff' : '#b9a58f', now);
            }
        });

        if (this.smallUniforms) {
            this.smallUniforms.days.value = jd - this.smallEpoch;
            this.smallUniforms.pixel.value = e.renderer.getPixelRatio();
            this.smallUniforms.fade.value = frame.w * core.smooth(10.6, 11.4, frame.logD) * 0.8;
        }
        return frame.logD < 11 && this.engine.tier !== 'low' && sunDist < R_SUN * 30;
    }

    labelObjects(frame) {
        return this.objects;
    }
}
