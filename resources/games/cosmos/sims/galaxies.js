/* «Код Вселенной», scenario: the Milky Way and Andromeda meet. Units: kiloparsecs and billions of years.
 *
 * The two dark-matter haloes are Hernquist spheres (1.0 and 1.4 · 10¹² solar masses); their centres fall together from
 * 770 kpc at 110 km/s with a small sideways speed (van der Marel et al. 2012), and dynamical friction (Chandrasekhar)
 * takes their energy until they merge: the first passage after about 4 billion years, the merger after about 6.
 * The stars and the dust are test particles in the field of both haloes (Toomre & Toomre): the discs are torn into
 * tidal tails and end as one hot cloud of stars — an elliptical galaxy.
 */
import * as THREE from 'three';
import {glow} from '../level.js';
import {makeGalaxy, galaxyDisc, particleMaterial} from '../galaxy.js';
import {random, gauss, byTier, stageAt, smooth} from '../theatre.js';

const G = 44985;                 // kpc³ / (Gyr² · 10¹⁰ solar masses)
const KMS = 1.0227;              // kpc/Gyr in 1 km/s
const HALO = [{M: 100, a: 28}, {M: 140, a: 32}];
const KPC_PER_KLY = 0.30660;
const H = 0.002;                 // step of the stars, billions of years
const KEEP = 250;                // a checkpoint every KEEP steps (half a billion years)
const T_END = 9.0;
const T0 = 2.9;                  // the stars move as rigid discs until then (the tides are still weak)
const SPIN = 2.2;                // radians per billion years of that rigid turn
const ORBIT_DT = 0.005;
const KPC = 3.0857e19;

// Playback seconds → billions of years: the long approach goes quickly, the encounter slowly.
const TIMELINE = [[0, 0], [12, 3.2], [52, 6.6], [66, T_END]];
const STAGES = [0, 2.0, 3.55, 4.25, 5.15, 5.95, 7.0];

export const stages = [
    {ru: 'Сегодня между галактиками 2,5 млн световых лет. Андромеда летит к нам со скоростью 110 км/с.',
     ky: 'Бүгүн галактикалардын ортосу 2,5 млн жарык жыл. Андромеда бизди көздөй 110 км/с ылдамдыкта учуп келет.'},
    {ru: 'Андромеда всё ближе: через пару миллиардов лет она займёт пол-неба Земли.',
     ky: 'Андромеда жакындап келет: бир нече миллиард жылдан кийин ал Жердин асманынын жарымын ээлейт.'},
    {ru: 'Первое сближение. Галактики проходят друг сквозь друга, но звёзды почти не сталкиваются: между ними огромные ' +
         'расстояния.',
     ky: 'Биринчи жакындашуу. Галактикалар бири-биринин ичинен өтөт, бирок жылдыздар дээрлик кагылышпайт: алардын ' +
         'ортосу абдан алыс.'},
    {ru: 'Притяжение вытягивает из дисков длинные приливные хвосты из звёзд.',
     ky: 'Тартылуу күчү дисктерден жылдыздардан турган узун куйруктарды сууруп чыгат.'},
    {ru: 'Галактики теряют скорость, разворачиваются и снова падают друг на друга.',
     ky: 'Галактикалар ылдамдыгын жоготуп, артка бурулат да кайра бири-бирине кулайт.'},
    {ru: 'Ядра слились. Из двух спиральных галактик получилась одна эллиптическая — Млекомеда.',
     ky: 'Өзөктөр кошулду. Эки спиралдуу галактикадан бир эллипс сымал галактика пайда болду — Млекомеда.'},
    {ru: 'Солнечная система уцелеет, но может оказаться далеко от центра новой галактики.',
     ky: 'Күн системасы аман калат, бирок жаңы галактиканын борборунан алыс калышы мүмкүн.'}
];

export const note = {
    ru: 'Расчёт по скоростям, измеренным телескопом «Хаббл». По новым данным «Гайи» слияние в ближайшие 10 млрд лет ' +
        'вероятно примерно в половине вариантов.',
    ky: '«Хаббл» телескобу өлчөгөн ылдамдыктар боюнча эсеп. «Гайя» телескобунун жаңы маалыматтары боюнча жакынкы ' +
        '10 млрд жылда кошулуу болжол менен ар бир экинчи вариантта болот.'
};

function timeAt(p) {
    for (let i = 1; i < TIMELINE.length; i++) {
        const a = TIMELINE[i - 1], b = TIMELINE[i];
        if (p <= b[0]) return a[1] + (b[1] - a[1]) * (p - a[0]) / (b[0] - a[0]);
    }
    return T_END;
}

function rateAt(p) {
    for (let i = 1; i < TIMELINE.length; i++) {
        const a = TIMELINE[i - 1], b = TIMELINE[i];
        if (p < b[0]) return (b[1] - a[1]) / (b[0] - a[0]);
    }
    return 0.15;
}

function erf(z) {
    const t = 1 / (1 + 0.3275911 * z);
    return 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t *
        Math.exp(-z * z);
}

/** The relative orbit of the two centres in the plane (x, z), sampled every ORBIT_DT. */
function orbitTable() {
    const M = HALO[0].M + HALO[1].M, a = (HALO[0].a + HALO[1].a) / 2, mu = G * M;
    let x = 770, z = 0, vx = -110 * KMS, vz = 22 * KMS;
    const accel = (x, z, vx, vz) => {
        const r = Math.max(0.05, Math.hypot(x, z)), v = Math.max(1, Math.hypot(vx, vz));
        const k = mu / (r * (r + a) * (r + a));
        const rho = M * a / (2 * Math.PI * Math.max(r, 1) * Math.pow(r + a, 3));
        const sig = Math.sqrt(G * M * r / Math.pow(r + a, 2) / 2) + 1;
        const X = v / (Math.SQRT2 * sig);
        const f = X < 1e-3 ? 4 * X * X * X / (3 * Math.sqrt(Math.PI)) : erf(X) - 2 * X / Math.sqrt(Math.PI) * Math.exp(-X * X);
        const drag = 0.1 * 4 * Math.PI * G * G * HALO[1].M * rho * 3 * f / (v * v * v);
        return [-k * x, -k * z, drag];
    };
    const n = Math.ceil(T_END / ORBIT_DT) + 2, table = new Float64Array(n * 4);
    const h = 0.0005, every = Math.round(ORBIT_DT / h);
    for (let i = 0, s = 0; i < n; s++) {
        if (s % every === 0) {
            table.set([x, z, vx, vz], i * 4);
            i++;
        }
        let [ax, az, k] = accel(x, z, vx, vz);
        vx += ax * h / 2; vz += az * h / 2;
        let d = Math.exp(-k * h / 2); vx *= d; vz *= d;
        x += vx * h; z += vz * h;
        [ax, az, k] = accel(x, z, vx, vz);
        vx += ax * h / 2; vz += az * h / 2;
        d = Math.exp(-k * h / 2); vx *= d; vz *= d;
    }
    return table;
}

export default class Galaxies {
    constructor(theatre) {
        this.th = theatre;
        this.duration = TIMELINE[TIMELINE.length - 1][0];
        this.camera = {log: 1.78, min: 0.9, max: 3.5, dir: [0.3, 0.78, 0.55]};
        this.unit = KPC;
        this.bloom = 0.7;
        this.near = 0.01;
        this.t = 0;
    }

    async build() {
        const th = this.th;
        this.orbit = orbitTable();
        const count = byTier(th, [7000, 15000, 26000]);
        const f1 = HALO[1].M / (HALO[0].M + HALO[1].M), f2 = HALO[0].M / (HALO[0].M + HALO[1].M);
        this.share = [f1, f2];
        // Discs: the Milky Way 30° to the plane of the orbit, Andromeda 70°; both turn the way the orbit goes.
        const tilt = (axis, angle, then) => {
            const q = new THREE.Quaternion().setFromAxisAngle(axis, angle);
            if (then) q.premultiply(then);
            return q;
        };
        const qMW = tilt(new THREE.Vector3(1, 0, 0), -Math.PI / 2 + 0.52);
        const qM31 = tilt(new THREE.Vector3(1, 0, 0), -Math.PI / 2 + 1.22,
                          new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), 0.9));
        this.quats = [qMW, qM31];
        const sets = [makeGalaxy('milky', count, KPC_PER_KLY, 11), makeGalaxy('andromeda', Math.round(count * 1.25),
                                                                            KPC_PER_KLY, 23)];
        // Star particles of both, then the dust of both, then the Sun.
        const stars = sets[0].stars.size.length + sets[1].stars.size.length;
        const dust = sets[0].dust.size.length + sets[1].dust.size.length;
        const N = stars + dust + 1;
        this.N = N;
        this.stars = stars;
        this.pos = new Float32Array(N * 3);
        this.vel = new Float32Array(N * 3);
        this.out = new Float32Array(N * 3);
        const tint = new Float32Array(N * 3), size = new Float32Array(N);
        this.local = new Float32Array(N * 3);
        this.owner = new Uint8Array(N);
        const c = this.centres(T0);
        const rand = random(5);
        let k = 0;
        const add = (set, g) => {
            const q = this.quats[g], halo = HALO[g];
            for (let i = 0; i < set.size.length; i++, k++) {
                const x = set.position[i * 3], y = set.position[i * 3 + 1], z = set.position[i * 3 + 2];
                const R = Math.hypot(x, y), r = Math.hypot(R, z);
                const vc = Math.sqrt(G * halo.M * r / ((r + halo.a) * (r + halo.a)));
                // Clockwise in its own plane (the arms trail); the bulge also has random motions.
                const bulge = set.tint[i * 3] > set.tint[i * 3 + 2] * 1.6 && R < 4;
                const turn = bulge ? 0.45 : 1;
                const v = new THREE.Vector3(vc * turn * y / Math.max(R, 0.05), -vc * turn * x / Math.max(R, 0.05), 0);
                const spread = bulge ? 0.55 * vc : 0.06 * vc;
                v.x += gauss(rand) * spread;
                v.y += gauss(rand) * spread;
                v.z += gauss(rand) * spread * (bulge ? 1 : 0.5);
                this.local.set([x, y, z], k * 3);
                this.owner[k] = g;
                const p = new THREE.Vector3(x, y, z).applyQuaternion(q).add(c.pos[g]);
                v.applyQuaternion(q).add(c.vel[g]);
                this.pos.set([p.x, p.y, p.z], k * 3);
                this.vel.set([v.x, v.y, v.z], k * 3);
                tint.set([set.tint[i * 3], set.tint[i * 3 + 1], set.tint[i * 3 + 2]], k * 3);
                size[k] = set.size[i] * 2.6;
            }
        };
        add(sets[0].stars, 0);
        add(sets[1].stars, 1);
        add(sets[0].dust, 0);
        add(sets[1].dust, 1);
        // The Sun: 8 kpc from the centre in the plane, on a circular orbit.
        {
            const x = -26 * KPC_PER_KLY, halo = HALO[0];
            const vc = Math.sqrt(G * halo.M * Math.abs(x) / Math.pow(Math.abs(x) + halo.a, 2));
            this.local.set([x, 0, 0.02], k * 3);
            const p = new THREE.Vector3(x, 0, 0.02).applyQuaternion(qMW).add(c.pos[0]);
            const v = new THREE.Vector3(0, vc, 0).applyQuaternion(qMW).add(c.vel[0]);
            this.pos.set([p.x, p.y, p.z], k * 3);
            this.vel.set([v.x, v.y, v.z], k * 3);
            size[k] = 0;
        }
        this.sunIndex = k;
        this.start = {pos: this.pos.slice(), vel: this.vel.slice()};
        this.saved = new Map([[0, this.start]]);
        this.step = 0;

        const geometry = (from, to, mat) => {
            const g = new THREE.BufferGeometry();
            const attr = new THREE.BufferAttribute(this.out.subarray(from * 3, to * 3), 3);
            attr.setUsage(THREE.DynamicDrawUsage);
            g.setAttribute('position', attr);
            g.setAttribute('tint', new THREE.BufferAttribute(tint.subarray(from * 3, to * 3), 3));
            g.setAttribute('size', new THREE.BufferAttribute(size.subarray(from, to), 1));
            const p = new THREE.Points(g, mat);
            p.frustumCulled = false;
            th.scene.add(p);
            return p;
        };
        this.fade = {value: 1};
        this.starMat = particleMaterial(this.fade, {maxSize: 26});
        this.dustMat = particleMaterial(this.fade, {dark: true, maxSize: 40});
        this.dustPoints = geometry(stars, stars + dust, this.dustMat);
        this.starPoints = geometry(0, stars, this.starMat);
        this.dustPoints.renderOrder = 1;
        this.starPoints.renderOrder = 2;
        // A soft haze over the same stars: the smooth light of the discs, the tails and the new galaxy.
        {
            const g = new THREE.BufferGeometry();
            g.setAttribute('position', this.starPoints.geometry.attributes.position);
            const ht = new Float32Array(stars * 3), hs = new Float32Array(stars);
            for (let i = 0; i < stars; i++) {
                const t = tint.subarray(i * 3, i * 3 + 3);
                ht.set([t[0] * 0.5 + 0.12, t[1] * 0.5 + 0.1, t[2] * 0.5 + 0.08], i * 3);
                hs[i] = 2.2 + 2.5 * rand();
            }
            g.setAttribute('tint', new THREE.BufferAttribute(ht, 3));
            g.setAttribute('size', new THREE.BufferAttribute(hs, 1));
            const m = th.points(new Float32Array(3), new Float32Array(3), new Float32Array(1), {maxSize: 64, gain: 0.05})
                .material;
            m.uniforms.gain.value = byTier(th, [0.055, 0.028, 0.016]);
            this.haze = new THREE.Points(g, m);
            this.haze.frustumCulled = false;
            this.haze.renderOrder = 0;
            th.scene.add(this.haze);
        }

        // The smooth light of the untouched discs, gone once the tides bend them.
        this.discFade = {value: 1};
        this.discs = [galaxyDisc('milky', this.discFade, KPC_PER_KLY), galaxyDisc('andromeda', this.discFade, KPC_PER_KLY)];
        this.discs.forEach((d, g) => {
            d.mesh.quaternion.copy(this.quats[g]);
            th.scene.add(d.mesh);
        });
        this.cores = [glow({value: 1}, '#ffd7a0', 1.1, 2.6), glow({value: 1}, '#ffe2b8', 1.2, 2.6)];
        this.cores.forEach((m) => th.scene.add(m));
        this.sunMark = glow({value: 1}, '#fff3c4', 1.6, 3.0);
        th.scene.add(this.sunMark);

        // Far galaxies all round: depth for the eye.
        const n = 2500, far = new Float32Array(n * 3), ft = new Float32Array(n * 3), fs = new Float32Array(n);
        for (let i = 0; i < n; i++) {
            const u = 2 * rand() - 1, a = rand() * Math.PI * 2, r = 6000 + rand() * 4000, s = Math.sqrt(1 - u * u);
            far.set([r * s * Math.cos(a), r * u, r * s * Math.sin(a)], i * 3);
            const w = 0.25 + rand() * 0.5;
            ft.set([w, w * (0.85 + rand() * 0.15), w * (0.8 + rand() * 0.3)], i * 3);
            fs[i] = 8 + rand() * 16;
        }
        const back = th.points(far, ft, fs, {maxSize: 2.2, gain: 0.5});
        back.renderOrder = -2;
        th.scene.add(back);
        this.c = this.centres(0);
    }

    /** Both centres and velocities at T (centre of mass at the origin). */
    centres(T, out) {
        out = out || {pos: [new THREE.Vector3(), new THREE.Vector3()], vel: [new THREE.Vector3(), new THREE.Vector3()]};
        const s = Math.max(0, Math.min(T, T_END)) / ORBIT_DT;
        const i = Math.min(Math.floor(s), this.orbit.length / 4 - 2), u = s - i, o = this.orbit;
        const h = ORBIT_DT;
        const x0 = o[i * 4], z0 = o[i * 4 + 1], vx0 = o[i * 4 + 2], vz0 = o[i * 4 + 3];
        const x1 = o[i * 4 + 4], z1 = o[i * 4 + 5], vx1 = o[i * 4 + 6], vz1 = o[i * 4 + 7];
        // Cubic Hermite through the samples and their velocities.
        const h00 = 2 * u * u * u - 3 * u * u + 1, h10 = u * u * u - 2 * u * u + u, h01 = -2 * u * u * u + 3 * u * u,
            h11 = u * u * u - u * u;
        const x = h00 * x0 + h10 * h * vx0 + h01 * x1 + h11 * h * vx1;
        const z = h00 * z0 + h10 * h * vz0 + h01 * z1 + h11 * h * vz1;
        const vx = vx0 + (vx1 - vx0) * u, vz = vz0 + (vz1 - vz0) * u;
        const [f1, f2] = this.share || [0.58, 0.42];
        out.pos[0].set(-f1 * x, 0, -f1 * z);
        out.pos[1].set(f2 * x, 0, f2 * z);
        out.vel[0].set(-f1 * vx, 0, -f1 * vz);
        out.vel[1].set(f2 * vx, 0, f2 * vz);
        return out;
    }

    /** One step of all particles: drift, kick in the field of both haloes at mid-step, drift. */
    advance() {
        const pos = this.pos, vel = this.vel, n = this.N, h = H;
        const c = this.centres(T0 + (this.step + 0.5) * H, this.mid);
        this.mid = c;
        const ax0 = c.pos[0].x, ay0 = c.pos[0].y, az0 = c.pos[0].z, ax1 = c.pos[1].x, ay1 = c.pos[1].y, az1 = c.pos[1].z;
        const g0 = G * HALO[0].M, a0 = HALO[0].a, g1 = G * HALO[1].M, a1 = HALO[1].a;
        for (let i = 0, j = 0; i < n; i++, j += 3) {
            let x = pos[j] + vel[j] * h / 2, y = pos[j + 1] + vel[j + 1] * h / 2, z = pos[j + 2] + vel[j + 2] * h / 2;
            let dx = x - ax0, dy = y - ay0, dz = z - az0;
            let r = Math.sqrt(dx * dx + dy * dy + dz * dz) + 0.02;
            let k = g0 / (r * (r + a0) * (r + a0));
            let gx = -k * dx, gy = -k * dy, gz = -k * dz;
            dx = x - ax1; dy = y - ay1; dz = z - az1;
            r = Math.sqrt(dx * dx + dy * dy + dz * dz) + 0.02;
            k = g1 / (r * (r + a1) * (r + a1));
            gx -= k * dx; gy -= k * dy; gz -= k * dz;
            const vx = vel[j] + gx * h, vy = vel[j + 1] + gy * h, vz = vel[j + 2] + gz * h;
            vel[j] = vx; vel[j + 1] = vy; vel[j + 2] = vz;
            pos[j] = x + vx * h / 2; pos[j + 1] = y + vy * h / 2; pos[j + 2] = z + vz * h / 2;
        }
        this.step++;
        if (this.step % KEEP === 0 && !this.saved.has(this.step)) {
            this.saved.set(this.step, {pos: pos.slice(), vel: vel.slice()});
        }
    }

    /** The latest checkpoint not after `step`. */
    checkpoint(step) {
        let best = 0;
        this.saved.forEach((_, s) => { if (s <= step && s > best) best = s; });
        return best;
    }

    restore(best) {
        const st = this.saved.get(best);
        this.pos.set(st.pos);
        this.vel.set(st.vel);
        this.step = best;
    }

    /** Before T0: both discs turn as a whole while they fly along their orbit. */
    rigid(T) {
        const c = this.centres(T, this.c);
        const out = this.out, loc = this.local, n = this.N;
        const m = this.quats.map((q, g) => {
            const e = new THREE.Matrix4().makeRotationFromQuaternion(q).multiply(
                new THREE.Matrix4().makeRotationZ(SPIN * (T0 - T))).elements;
            return [e, c.pos[g]];
        });
        for (let i = 0, j = 0; i < n; i++, j += 3) {
            const [e, o] = m[this.owner[i]];
            const x = loc[j], y = loc[j + 1], z = loc[j + 2];
            out[j] = e[0] * x + e[4] * y + e[8] * z + o.x;
            out[j + 1] = e[1] * x + e[5] * y + e[9] * z + o.y;
            out[j + 2] = e[2] * x + e[6] * y + e[10] * z + o.z;
        }
        this.discs.forEach((d, g) => {
            d.mesh.quaternion.copy(this.quats[g]).multiply(new THREE.Quaternion().setFromAxisAngle(
                new THREE.Vector3(0, 0, 1), SPIN * (T0 - T)));
        });
        this.t = T;
    }

    update(p, dt, jumped) {
        const T = timeAt(p);
        if (T < T0) {
            this.rigid(T);
            return this.place(p);
        }
        this.discs.forEach((d, g) => d.mesh.quaternion.copy(this.quats[g]));
        const want = Math.min(Math.floor((T - T0) / H), Math.floor((T_END - T0) / H));
        const best = this.checkpoint(want);
        if (want < this.step || best > this.step) this.restore(best);
        // Catch up within a budget of time; a slow device shows the stars a little behind the clock, and after a
        // jump forward it computes in larger pieces until it is there.
        const began = performance.now(), budget = jumped ? 200 : want - this.step > 20 ? 45 : 12;
        while (this.step < want && performance.now() - began < budget) this.advance();
        const lag = Math.max(0, Math.min(H, T - T0 - this.step * H));
        const pos = this.pos, vel = this.vel, out = this.out;
        for (let j = 0; j < this.N * 3; j++) out[j] = pos[j] + vel[j] * lag;
        this.t = T0 + this.step * H + lag;
        return this.place(p);
    }

    /** Everything that follows the stars: the discs' light, the cores, the Sun, the camera. */
    place(p) {
        this.starPoints.geometry.attributes.position.needsUpdate = true;
        this.dustPoints.geometry.attributes.position.needsUpdate = true;
        const out = this.out;

        const c = this.centres(this.t, this.c);
        const sep = c.pos[0].distanceTo(c.pos[1]);
        this.sep = sep;
        const ratio = this.th.engine.renderer.getPixelRatio();
        this.starMat.uniforms.pixel.value = ratio;
        this.dustMat.uniforms.pixel.value = ratio;
        this.discFade.value = 1 - smooth(3.1, 3.75, this.t);
        const cam = this.th.engine.camera;
        this.discs.forEach((d, g) => d.mesh.position.copy(c.pos[g]));
        const merged = smooth(5.7, 6.3, this.t);
        this.cores.forEach((m, g) => {
            m.position.copy(c.pos[g]);
            const d = cam.position.distanceTo(c.pos[g]);
            m.scale.setScalar(Math.max(2.2, d * 0.012) * (1 + merged * 0.6));
            m.material.uniforms.intensity.value = 0.55 * (1 + 0.8 * smooth(600, 1200, d));
        });
        const s = this.sunIndex * 3;
        this.sunPos = this.sunPos || new THREE.Vector3();
        this.sunPos.set(out[s], out[s + 1], out[s + 2]);
        this.sunMark.position.copy(this.sunPos);
        const ds = cam.position.distanceTo(this.sunPos);
        this.sunMark.scale.setScalar(ds * 0.008);
        this.sunMark.material.uniforms.intensity.value = 1.4 * (1 - smooth(260, 520, ds));
        // The opening look at the Milky Way, then back to see both.
        const k = smooth(1.5, 9, p);
        this.target = this.target || new THREE.Vector3();
        return this.target.copy(c.pos[0]).multiplyScalar(1 - k);
    }

    autoLog(p) {
        // A portrait screen needs a step back to keep both galaxies across its narrow width.
        const e = this.th.engine, aspect = e.width / Math.max(1, e.height);
        const fit = Math.log10(Math.max(130, (this.sep || 770) * 1.45)) + (aspect < 1 ? Math.log10(1 / aspect) * 0.8 : 0);
        return fit + (1.78 - fit) * (1 - smooth(1.5, 9, p));
    }

    clock(p) {
        const T = timeAt(p);
        if (T < 0.01) return this.th.lang === 'ky' ? 'бүгүн' : 'сегодня';
        return this.th.later(this.th.years(T * 1e9));
    }

    rate(speed, p) {
        return this.th.perSecond(this.th.years(rateAt(p) * speed * 1e9));
    }

    stage(p) { return stageAt(STAGES, timeAt(p)); }

    labels(p) {
        const ky = this.th.lang === 'ky';
        const c = this.c, out = [];
        if (this.t < 5.8) {
            out.push({pos: c.pos[0], text: ky ? 'Саманчынын жолу' : 'Млечный Путь'});
            out.push({pos: c.pos[1], text: ky ? 'Андромеда' : 'Андромеда'});
        } else out.push({pos: c.pos[0].clone().lerp(c.pos[1], 0.5), text: 'Млекомеда'});
        const cam = this.th.engine.camera;
        if (this.sunPos && cam.position.distanceTo(this.sunPos) < 420) out.push({pos: this.sunPos, text: ky ? 'Күн' : 'Солнце'});
        return out;
    }
}
