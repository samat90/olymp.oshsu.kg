/* Level 3: the stars around the Sun (units: light-years), from the HYG catalogue. Each star is a point whose
 * brightness comes from its luminosity and the real distance to the camera: fly to Sirius and the sky changes.
 * Around the Solar System: the Milky Way panorama in galactic coordinates and the lines of constellations.
 */
import * as THREE from 'three';
import {Level, object, core, glow, scene} from './level.js';
import {STARS, SKY, CLIP} from './shaders.js';
import {systemOf, memberOffsets, systemSize, starOf, SYSTEMS} from './near.js';

const PC_LY = 3.26156;

// A few stars for the time before the catalogue arrives (or if it does not): [en, ru, ky, ra°, dec°, ly, M, B−V].
const BRIGHT = [
    ['Sirius', 'Сириус', 'Сириус', 101.287, -16.716, 8.6, 1.42, 0.0],
    ['Canopus', 'Канопус', 'Канопус', 95.988, -52.696, 310, -5.53, 0.15],
    ['Alpha Centauri', 'Альфа Центавра', 'Альфа Центавр', 219.9, -60.834, 4.37, 4.38, 0.71],
    ['Arcturus', 'Арктур', 'Арктур', 213.915, 19.182, 36.7, -0.3, 1.23],
    ['Vega', 'Вега', 'Вега', 279.235, 38.784, 25, 0.58, 0.0],
    ['Capella', 'Капелла', 'Капелла', 79.172, 45.998, 42.9, -0.48, 0.8],
    ['Rigel', 'Ригель', 'Ригель', 78.634, -8.202, 860, -7.84, -0.03],
    ['Procyon', 'Процион', 'Процион', 114.825, 5.225, 11.5, 2.66, 0.42],
    ['Betelgeuse', 'Бетельгейзе', 'Бетельгейзе', 88.793, 7.407, 550, -5.85, 1.85],
    ['Altair', 'Альтаир', 'Альтаир', 297.696, 8.868, 16.7, 2.21, 0.22],
    ['Aldebaran', 'Альдебаран', 'Альдебаран', 68.98, 16.509, 65, -0.63, 1.54],
    ['Antares', 'Антарес', 'Антарес', 247.352, -26.432, 550, -5.28, 1.83],
    ['Spica', 'Спика', 'Спика', 201.298, -11.161, 250, -3.55, -0.23],
    ['Pollux', 'Поллукс', 'Поллукс', 116.329, 28.026, 33.8, 1.08, 1.0],
    ['Deneb', 'Денеб', 'Денеб', 310.358, 45.28, 2600, -8.38, 0.09],
    ['Polaris', 'Полярная', 'Темир казык', 37.954, 89.264, 433, -3.6, 0.6],
    ['Proxima Centauri', 'Проксима Центавра', 'Проксима Центавр', 217.429, -62.68, 4.24, 15.5, 1.82],
    ["Barnard's Star", 'Звезда Барнарда', 'Барнард жылдызы', 269.452, 4.693, 5.96, 13.2, 1.57]
];

function eq(ra, dec, d) {
    const a = ra * Math.PI / 180, b = dec * Math.PI / 180;
    return [d * Math.cos(b) * Math.cos(a), d * Math.cos(b) * Math.sin(a), d * Math.sin(b)];
}

export class StarsLevel extends Level {
    constructor(engine, number) {
        super(engine, number);
        this.always = true;
        this.showLines = true;
        this.near = [];
        this.objects.push(object(3, {id: 'sun-star', en: 'Sun', ru: 'Солнце', ky: 'Күн', kind: 'star', radius: 0,
                                     priority: 70, label: true, nosearch: true,
                                     redirect: () => engine.find('Sun'),
                                     hidden: () => engine.weights[2] > 0.3,
                                     info: {absmag: 4.83, temp: 5772, spect: 'G2V', d: 0},
                                     pos: (out) => out.set(0, 0, 0)}));
    }

    nearLimit() { return 1e-7; }

    async build() {
        const e = this.engine;
        // The panorama around the Solar System.
        const toGal = new THREE.Matrix3();
        const T = [[-0.0548755604, -0.8734370902, -0.4838350155], [0.4941094279, -0.4448296300, 0.7469822445],
                   [-0.8676661490, -0.1980763734, 0.4559837762]];
        // astro (x, y, z) = scene (x, −z, y), so galactic = T · astro takes these columns for the scene axes.
        toGal.set(T[0][0], T[0][2], -T[0][1], T[1][0], T[1][2], -T[1][1], T[2][0], T[2][2], -T[2][1]);
        const skyTex = e.texture('sky', '#000000');
        this.skyUniforms = {map: {value: skyTex}, hasMap: {value: 0}, toGalactic: {value: toGal}, fade: {value: 1},
                            gain: {value: 0.55}};
        this.sky = new THREE.Mesh(new THREE.SphereGeometry(1, 64, 32), new THREE.ShaderMaterial({
            vertexShader: SKY.vertex, fragmentShader: SKY.fragment, uniforms: this.skyUniforms,
            side: THREE.BackSide, depthWrite: false, depthTest: false, transparent: true, blending: THREE.AdditiveBlending
        }));
        this.sky.renderOrder = -10;
        this.sky.frustumCulled = false;
        this.root.add(this.sky);

        this.sunGlow = glow({value: 1}, '#fff4e0', 1.2, 3.0);
        this.root.add(this.sunGlow);

        const [bin, idx, near, lines, exo] = await Promise.all([
            e.data('stars.bin'), e.data('stars.idx.json'), e.data('near.json'), e.data('constellations.json'),
            e.data('exoplanets.json')
        ]);
        this.catalogue(bin, idx, near, exo);
        this.constellations(lines);
        this.engine.rebuildIndex();
    }

    catalogue(bin, idx, near, exo) {
        const tier = core.TIERS[this.engine.tier];
        let rows = [];
        if (bin) {
            const f = new Float32Array(bin);
            for (let i = 0; i * 8 < f.length; i++) rows.push(i);
            this.raw = f;
        } else {
            const f = new Float32Array(BRIGHT.length * 8);
            BRIGHT.forEach((s, i) => {
                const p = eq(s[3], s[4], s[5] / PC_LY);
                f.set([p[0], p[1], p[2], s[6], s[7], 0, 0, 0], i * 8);
                rows.push(i);
            });
            this.raw = f;
        }
        const f = this.raw;
        this.count = Math.min(rows.length, Math.max(tier.stars, 4000));
        const pos = new Float32Array(this.count * 3), mag = new Float32Array(this.count);
        const tint = new Float32Array(this.count * 3), vel = new Float32Array(this.count * 3);
        let n = 0;
        this.index = new Int32Array(f.length / 8).fill(-1);
        for (const i of rows) {
            if (n >= this.count) break;
            const o = i * 8;
            const x = f[o], y = f[o + 1], z = f[o + 2];
            if (x * x + y * y + z * z < 1e-10) continue;   // the Sun itself: drawn by level 2 or below
            pos[n * 3] = x * PC_LY;
            pos[n * 3 + 1] = z * PC_LY;
            pos[n * 3 + 2] = -y * PC_LY;
            mag[n] = f[o + 3];
            const c = core.starColor(f[o + 4]);
            tint.set(c, n * 3);
            vel[n * 3] = f[o + 5] * PC_LY;
            vel[n * 3 + 1] = f[o + 7] * PC_LY;
            vel[n * 3 + 2] = -f[o + 6] * PC_LY;
            this.index[i] = n;
            n++;
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(pos.subarray(0, n * 3), 3));
        g.setAttribute('absmag', new THREE.BufferAttribute(mag.subarray(0, n), 1));
        g.setAttribute('tint', new THREE.BufferAttribute(tint.subarray(0, n * 3), 3));
        g.setAttribute('velocity', new THREE.BufferAttribute(vel.subarray(0, n * 3), 3));
        this.starUniforms = {years: {value: 0}, pixel: {value: 1}, limit: {value: 5.0}, gain: {value: 1.9},
                             fade: this.fade, hide: {value: new THREE.Vector4(0, 0, 0, 0)}, hideK: {value: 0}};
        if (this.points) {
            this.root.remove(this.points);
            this.points.geometry.dispose();
        }
        this.points = new THREE.Points(g, new THREE.ShaderMaterial({
            vertexShader: STARS.vertex, fragmentShader: STARS.fragment, uniforms: this.starUniforms,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.points.frustumCulled = false;
        this.root.add(this.points);

        // Objects: named stars and every star within 100 light-years.
        const hosts = {};
        (exo || []).forEach((h) => { hosts[h.star] = h; });
        const seen = {};
        const years = () => (this.engine.t - core.J2000) / core.YEAR_MS;
        const add = (s) => {
            if (!s.en || seen[s.en]) return;
            seen[s.en] = true;
            const p = scene([s.x, s.y, s.z]);
            // The proper motion the points have in the shader: the object stays on its point.
            const row = s.i !== undefined && s.i * 8 + 7 < f.length ? s.i * 8 : -1;
            const v = row >= 0 ? new THREE.Vector3(f[row + 5], f[row + 7], -f[row + 6]).multiplyScalar(PC_LY)
                : new THREE.Vector3();
            const host = hosts[s.en];
            const star = starOf(s.en, s);
            const sys = systemOf(s.en);
            const R = star.R * core.R_SUN;
            const info = {d: s.d, mag: s.mag, absmag: s.absmag, temp: star.measured ? star.T : s.temp, spect: s.spect,
                          planets: host ? host.planets.length : 0, planetList: host ? host.planets : null};
            if (star.measured) info.radius = Math.round(R / 1000);
            const rec = object(3, {
                id: 'star:' + s.en, en: s.en, ru: s.ru || s.en, ky: s.ky || s.ru || s.en, kind: 'star', radius: R,
                alias: s.b ? [s.b] : [], priority: Math.max(0, 40 - (s.mag || 6) * 5) + (s.proper ? 10 : 0),
                label: !!(s.proper || (s.mag !== undefined && s.mag < 2.5) || s.d < 12),
                // A pair is seen whole; a single star fills a good part of the screen.
                view: sys ? Math.log10(systemSize(sys) * core.AU * 1.6) : Math.log10(R * 7),
                info: info,
                pos: (out) => out.copy(p).addScaledVector(v, years())
            });
            this.objects.push(rec);
            return rec;
        };
        if (Array.isArray(near) && near.length) {
            near.forEach((s) => add(Object.assign({proper: !!s.ru && s.ru !== s.en}, s)));
        }
        if (idx && idx.names) {
            Object.keys(idx.names).forEach((k) => {
                const nm = idx.names[k], o = +k * 8;
                if (!nm.en || o >= f.length) return;
                const x = f[o], y = f[o + 1], z = f[o + 2];
                const dpc = Math.sqrt(x * x + y * y + z * z);
                if (dpc < 1e-6) return;
                add({en: nm.en, ru: nm.ru, ky: nm.ky, b: nm.b, i: +k, x: x * PC_LY, y: y * PC_LY, z: z * PC_LY,
                     d: dpc * PC_LY, absmag: f[o + 3], mag: core.apparent(f[o + 3], dpc),
                     temp: Math.round(core.temperature(f[o + 4])), proper: true});
            });
        }
        if (!bin) {
            BRIGHT.forEach((s) => {
                const p = eq(s[3], s[4], s[5]);
                add({en: s[0], ru: s[1], ky: s[2], x: p[0], y: p[1], z: p[2], d: s[5], absmag: s[6],
                     mag: core.apparent(s[6], s[5] / PC_LY), temp: Math.round(core.temperature(s[7])), proper: true});
            });
        }
        this.pairs(add);
        this.pickList = this.objects.filter((o) => o.kind === 'star');
    }

    /** Pairs of stars on their real orbits: the second member stands where its orbit puts it today, and members
     * the catalogue has as one point (Capella, Spica) become objects of their own. */
    pairs(add) {
        SYSTEMS.forEach((sys) => {
            const first = this.objects.find((o) => o.en === sys.members[0].en && o.kind === 'star');
            if (!first) return;
            const m = sys.members[1];
            let second = this.objects.find((o) => o.en === m.en && o.kind === 'star');
            if (!second) {
                const info = first.info;
                second = object(3, {
                    id: 'star:' + m.en, en: m.en, ru: m.ru || m.en, ky: m.ky || m.ru || m.en, kind: 'star',
                    radius: m.R * core.R_SUN, priority: first.priority - 5, label: true, labelFrom: 2e14,
                    view: first.view, info: {d: info.d, temp: m.T, radius: Math.round(m.R * core.R_SUN / 1000)},
                    pos: () => null
                });
                this.objects.push(second);
            } else {
                // A faint companion (Sirius B, Procyon B) is named, among the first, when the camera comes to the pair.
                if (!second.label) second.labelFrom = 2e14;
                second.label = true;
                second.priority = Math.max(second.priority || 0, first.priority - 5);
            }
            const base = first.pos;
            const cache = {t: NaN, v: new THREE.Vector3()};
            second.pos = (out) => {
                const t = this.engine.t;
                if (t !== cache.t) {
                    const off = memberOffsets(sys, core.decimalYear(t))[m.en];
                    cache.v.set(off[0], off[2], -off[1]).multiplyScalar(core.AU / core.LY);
                    cache.t = t;
                }
                return base(out).add(cache.v);
            };
        });
    }

    constellations(list) {
        if (!Array.isArray(list) || !this.raw) return;
        const pts = [];
        const f = this.raw;
        this.constellationNames = [];
        list.forEach((c) => {
            const centre = new THREE.Vector3();
            let k = 0;
            (c.lines || []).forEach((pair) => {
                const a = pair[0] * 8, b = pair[1] * 8;
                if (a + 2 >= f.length || b + 2 >= f.length) return;
                const pa = new THREE.Vector3(f[a] * PC_LY, f[a + 2] * PC_LY, -f[a + 1] * PC_LY);
                const pb = new THREE.Vector3(f[b] * PC_LY, f[b + 2] * PC_LY, -f[b + 1] * PC_LY);
                pts.push(pa, pb);
                centre.add(pa.clone().normalize()).add(pb.clone().normalize());
                k += 2;
            });
            if (k) {
                const dir = centre.normalize();
                this.objects.push(object(3, {
                    id: 'con:' + c.id, en: c.en, ru: c.ru, ky: c.ky || c.ru, kind: 'constellation', radius: 0,
                    priority: 5, label: false, constellation: true, alias: [c.id],
                    info: {}, pos: (out) => out.copy(dir).multiplyScalar(60),
                    view: 13.0, lookAt: dir
                }));
                this.constellationNames.push({dir: dir, text: c.ru, c: c});
            }
        });
        const g = new THREE.BufferGeometry().setFromPoints(pts);
        this.lineFade = {value: 0};
        this.lines = new THREE.LineSegments(g, new THREE.ShaderMaterial({
            vertexShader: 'uniform float fade; varying float vA;\n#include <common>\n#include <logdepthbuf_pars_vertex>\n' +
                'void main() { vec4 mv = modelViewMatrix * vec4(position, 1.0); vA = fade;' +
                ' gl_Position = projectionMatrix * mv;\n#include <logdepthbuf_vertex>\n' + CLIP + '\n}',
            fragmentShader: 'varying float vA;\n#include <common>\n#include <logdepthbuf_pars_fragment>\n' +
                'void main() {\n#include <logdepthbuf_fragment>\n gl_FragColor = vec4(0.32, 0.45, 0.75, 0.38 * vA);\n' +
                '#include <tonemapping_fragment>\n#include <colorspace_fragment>\n}',
            uniforms: {fade: this.lineFade}, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.lines.frustumCulled = false;
        this.root.add(this.lines);
    }

    setTier() { /* the star count is chosen when the catalogue loads */ }

    update(frame) {
        const e = this.engine;
        // The panorama belongs to the place of the Sun: it goes as the camera leaves the neighbourhood.
        const fromSun = Math.log10(Math.max(1, frame.cam.length() * core.LY));
        const away = Math.max(frame.logD, fromSun);
        this.skyUniforms.fade.value = 1 - core.smooth(17.6, 18.8, away);
        this.skyUniforms.hasMap.value = this.skyUniforms.map.value.userData.loaded ? 1 : 0;
        this.sky.position.copy(frame.cam);
        this.sky.scale.setScalar(Math.max(frame.D, 1e-6) * 1e4);
        this.sky.visible = this.skyUniforms.fade.value > 0.002;

        if (this.starUniforms) {
            this.starUniforms.pixel.value = e.renderer.getPixelRatio();
            this.starUniforms.years.value = (frame.t - core.J2000) / core.YEAR_MS;
            const h = e.vicinity.hide;
            this.starUniforms.hideK.value = h ? h.k : 0;
            if (h) this.starUniforms.hide.value.set(h.pos.x, h.pos.y, h.pos.z, h.r);
        }
        // The Sun as a star when level 2 has gone.
        const w2 = e.weights[2];
        this.sunGlow.material.uniforms.fade.value = frame.w * (1 - w2);
        this.sunGlow.scale.setScalar(frame.cam.length() * 0.012);
        this.sunGlow.visible = w2 < 0.98;
        if (this.lineFade) {
            this.lineFade.value = this.showLines ? frame.w * core.smooth(14.6, 15.6, frame.logD) *
                (1 - core.smooth(17.4, 18.2, fromSun)) : 0;
        }
        this.drawLabels = null;
        if (this.lineFade && this.lineFade.value > 0.2 && frame.active === 3) {
            this.drawLabels = this.constellationNames.map((c) => ({
                pos: c.dir.clone().multiplyScalar(Math.max(frame.cam.length() + 200, 400)), text: c.text
            }));
        }
        return false;
    }

    labelObjects(frame) {
        return this.objects.filter((o) => !o.constellation);
    }

    pickPoints(frame) {
        const out = [], p = {};
        if (!this.pickList) return out;
        for (const o of this.pickList) {
            if (o.hidden && o.hidden()) continue;
            const s = this.engine.project(3, o.pos(new THREE.Vector3()), p);
            if (s) out.push([s.x, s.y, o]);
        }
        return out;
    }
}
