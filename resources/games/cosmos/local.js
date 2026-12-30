/* Level 5: the Local Group (units: millions of light-years from the centre of the Milky Way). Real distances and
 * directions; the Milky Way, Andromeda and the Triangulum Galaxy as discs of particles turned as the real ones,
 * dwarf galaxies as soft glows.
 */
import * as THREE from 'three';
import {Level, object, core, glow, radec, fromGalactocentric, scene, random, gauss, SUN_GALACTIC} from './level.js';
import {makeGalaxy, particleMaterial, particles, galacticMatrix, galaxyDisc} from './galaxy.js';
import {makePhoto, photoShare, ANDROMEDA_PHOTO} from './near.js';

// When data/localgroup.json is not there: [en, ru, ky, ra°, dec°, distance Mly, type, radius ly, PA°, incl°].
const KNOWN = [
    ['Andromeda Galaxy', 'Галактика Андромеды', 'Андромеда галактикасы', 10.685, 41.269, 2.54, 'spiral', 110000, 38, 77],
    ['Triangulum Galaxy', 'Галактика Треугольника', 'Үч бурчтук галактикасы', 23.462, 30.66, 2.73, 'spiral', 30000, 23, 55],
    ['Large Magellanic Cloud', 'Большое Магелланово Облако', 'Чоң Магеллан булуту', 80.89, -69.76, 0.163, 'irregular', 7000],
    ['Small Magellanic Cloud', 'Малое Магелланово Облако', 'Кичи Магеллан булуту', 13.19, -72.83, 0.2, 'irregular', 3500],
    ['M32', 'M32', 'M32', 10.674, 40.865, 2.49, 'elliptical', 3300],
    ['M110', 'M110', 'M110', 10.092, 41.685, 2.69, 'elliptical', 8500],
    ['NGC 6822', 'Галактика Барнарда', 'Барнард галактикасы', 296.24, -14.8, 1.6, 'irregular', 3500],
    ['IC 10', 'IC 10', 'IC 10', 5.07, 59.3, 2.2, 'irregular', 2500],
    ['IC 1613', 'IC 1613', 'IC 1613', 16.2, 2.12, 2.4, 'irregular', 4000],
    ['WLM', 'Галактика Вольфа — Лундмарка — Мелотта', 'WLM', 0.49, -15.46, 3.0, 'irregular', 4000],
    ['Sagittarius Dwarf', 'Карликовая галактика в Стрельце', 'Жаадагы эргежээл галактика', 283.76, -30.48, 0.07, 'dwarf', 5000],
    ['Fornax Dwarf', 'Карликовая галактика в Печи', 'Мештеги эргежээл галактика', 39.997, -34.45, 0.46, 'dwarf', 2500],
    ['Sculptor Dwarf', 'Карликовая галактика в Скульпторе', 'Скульптордогу эргежээл галактика', 15.04, -33.71, 0.29, 'dwarf', 1500],
    ['Leo I', 'Лев I', 'Арстан I', 152.12, 12.31, 0.82, 'dwarf', 1000],
    ['Leo II', 'Лев II', 'Арстан II', 168.37, 22.15, 0.69, 'dwarf', 600],
    ['Draco Dwarf', 'Карликовая галактика в Драконе', 'Ажыдаардагы эргежээл галактика', 260.05, 57.92, 0.26, 'dwarf', 900],
    ['Ursa Minor Dwarf', 'Карликовая галактика в Малой Медведице', 'Кичи Жетигендеги эргежээл галактика', 227.29, 67.22, 0.2, 'dwarf', 900],
    ['Carina Dwarf', 'Карликовая галактика в Киле', 'Килдеги эргежээл галактика', 100.4, -50.97, 0.33, 'dwarf', 800],
    ['Sextans Dwarf', 'Карликовая галактика в Секстанте', 'Секстанттагы эргежээл галактика', 153.26, -1.61, 0.28, 'dwarf', 1200]
];
// Orientation of the big discs (position angle, inclination), used also with the data file.
const DISCS = {'Andromeda Galaxy': [38, 77, 'andromeda', 1.0], 'Triangulum Galaxy': [23, 55, 'flocculent', 0.55]};
// The smallest radius on the screen (CSS pixels) of a big spiral, how much it may grow for that, and of a dwarf.
const SPIRAL_PX = 34;
const BOOST_MAX = 4;
const DWARF_PX = 7;
const tmpScale = new THREE.Vector3();
const tmpRel = new THREE.Vector3();
const TYPE_COLOR = {spiral: '#cfd8ff', elliptical: '#ffe0b0', irregular: '#bcd6ff', dwarf: '#f5e3c0'};
// Known turns of the smaller galaxies: position angle and inclination (van der Marel 2001, Stanimirović 2004).
const TURNS = {'Large Magellanic Cloud': [170, 35], 'Small Magellanic Cloud': [45, 65]};

/**
 * Stars of a galaxy that is not a big spiral, in its own axes (x along the major axis, z the short axis), light-years
 * times `scale`. Shapes: the Large Magellanic Cloud (bar, one arm, the Tarantula Nebula), the Small one (a long bar
 * with a wing), ellipticals, dwarf spheroidals (sparse swarms), irregulars (clumps of young stars).
 */
export function makeDwarf(en, type, R, count, scale) {
    let h = 7;
    for (let i = 0; i < en.length; i++) h = (h * 31 + en.charCodeAt(i)) >>> 0;
    const rand = random(h);
    const set = {position: [], size: [], tint: []};
    const push = (x, y, z, size, c) => {
        set.position.push(x * scale, y * scale, z * scale);
        set.size.push(size * scale);
        set.tint.push(c[0], c[1], c[2]);
    };
    const old = (k) => [1.0, 0.82, 0.6].map((v) => v * k);
    const young = (k) => [0.6, 0.72, 1.0].map((v) => v * k);
    const pink = (k) => [1.0, 0.32, 0.5].map((v) => v * k);
    if (en === 'Large Magellanic Cloud') {
        for (let i = 0; i < count * 0.3; i++) push(gauss(rand) * R * 0.2, gauss(rand) * R * 0.055, gauss(rand) * R * 0.04,
                                                 R * (0.006 + rand() * 0.008), old(0.3));
        for (let i = 0; i < count * 0.4; i++) {
            const r = -R * 0.3 * Math.log(1 - rand() * 0.97), a = rand() * Math.PI * 2;
            push(r * Math.cos(a), r * Math.sin(a), gauss(rand) * R * 0.03, R * (0.006 + rand() * 0.008),
                 rand() < 0.5 ? old(0.22) : young(0.25));
        }
        // The single arm that winds from the end of the bar.
        for (let i = 0; i < count * 0.18; i++) {
            const t = rand(), a = 0.2 + t * 3.2, r = R * (0.3 + t * 0.45);
            push(r * Math.cos(a) + gauss(rand) * R * 0.05, r * Math.sin(a) + gauss(rand) * R * 0.05, gauss(rand) * R * 0.02,
                 R * (0.006 + rand() * 0.01), young(0.35));
        }
        // 30 Doradus, the Tarantula Nebula: the brightest region of star birth of the Local Group.
        for (let i = 0; i < count * 0.06; i++) {
            push(R * 0.32 + gauss(rand) * R * 0.03, R * 0.12 + gauss(rand) * R * 0.03, gauss(rand) * R * 0.02,
                 R * (0.008 + rand() * 0.012), rand() < 0.7 ? pink(0.6) : young(0.6));
        }
        return set;
    }
    if (en === 'Small Magellanic Cloud') {
        for (let i = 0; i < count * 0.75; i++) push(gauss(rand) * R * 0.32, gauss(rand) * R * 0.13, gauss(rand) * R * 0.2,
                                                  R * (0.007 + rand() * 0.01), rand() < 0.6 ? old(0.25) : young(0.28));
        // The wing towards the Large Cloud.
        for (let i = 0; i < count * 0.2; i++) {
            const t = rand();
            push(R * (0.25 + t * 0.55) + gauss(rand) * R * 0.07, R * 0.2 * t + gauss(rand) * R * 0.08, gauss(rand) * R * 0.06,
                 R * (0.007 + rand() * 0.01), young(0.35));
        }
        for (let i = 0; i < count * 0.05; i++) push(gauss(rand) * R * 0.25, gauss(rand) * R * 0.1, gauss(rand) * R * 0.1,
                                                  R * 0.012, pink(0.5));
        return set;
    }
    if (type === 'elliptical' || type === 'dE') {
        const compact = en === 'M32' ? 0.12 : 0.25;
        for (let i = 0; i < count; i++) {
            const r = R * compact * Math.pow(-Math.log(1 - rand() * 0.995), 1.6) * 0.6;
            if (r > R * 1.2) continue;
            const a = rand() * Math.PI * 2, b = Math.acos(2 * rand() - 1);
            push(r * Math.sin(b) * Math.cos(a), r * Math.sin(b) * Math.sin(a) * 0.75, r * Math.cos(b) * 0.6,
                 R * (0.008 + rand() * 0.01), old(0.28));
        }
        return set;
    }
    if (type === 'dSph') {
        // A loose old swarm: few stars, no gas, no young blue light.
        for (let i = 0; i < count; i++) {
            const r = R * 0.35 / Math.sqrt(Math.pow(rand(), -2 / 3) - 1 + 1e-6);
            if (r > R * 1.4) continue;
            const a = rand() * Math.PI * 2, b = Math.acos(2 * rand() - 1);
            push(r * Math.sin(b) * Math.cos(a), r * Math.sin(b) * Math.sin(a) * 0.8, r * Math.cos(b) * 0.7,
                 R * (0.01 + rand() * 0.01), old(0.32));
        }
        return set;
    }
    // Irregular: clumps of young stars and pink nebulae scattered over an old body.
    const clumps = [];
    for (let k = 0; k < 7; k++) clumps.push([gauss(rand) * R * 0.35, gauss(rand) * R * 0.25, gauss(rand) * R * 0.2]);
    for (let i = 0; i < count; i++) {
        if (rand() < 0.45) {
            push(gauss(rand) * R * 0.4, gauss(rand) * R * 0.28, gauss(rand) * R * 0.22, R * (0.01 + rand() * 0.01), old(0.22));
        } else {
            const c = clumps[Math.floor(rand() * clumps.length)];
            push(c[0] + gauss(rand) * R * 0.08, c[1] + gauss(rand) * R * 0.08, c[2] + gauss(rand) * R * 0.06,
                 R * (0.008 + rand() * 0.012), rand() < 0.25 ? pink(0.5) : young(0.35));
        }
    }
    return set;
}

/** The plane of a galaxy seen at (ra, dec) with the position angle and inclination → scene matrix. */
function discMatrix(ra, dec, pa, incl) {
    const los = new THREE.Vector3(...radec(ra, dec, 1)).normalize();
    const z = new THREE.Vector3(0, 0, 1);
    const north = z.clone().addScaledVector(los, -z.dot(los)).normalize();
    const east = new THREE.Vector3().crossVectors(z, los).normalize();
    const P = pa * Math.PI / 180, I = incl * Math.PI / 180;
    const major = north.clone().multiplyScalar(Math.cos(P)).addScaledVector(east, Math.sin(P));
    const minor = new THREE.Vector3().crossVectors(los, major).normalize();
    const normal = los.clone().multiplyScalar(-Math.cos(I)).addScaledVector(minor, Math.sin(I)).normalize();
    const y = new THREE.Vector3().crossVectors(normal, major).normalize();
    const s = (v) => scene([v.x, v.y, v.z]);
    return new THREE.Matrix4().makeBasis(s(major), s(y), s(normal));
}

export class LocalLevel extends Level {
    constructor(engine, number) {
        super(engine, number);
        this.objects.push(object(5, {id: 'milky-way', en: 'Milky Way', ru: 'Млечный Путь', ky: 'Саманчынын жолу',
                                     kind: 'galaxy', radius: 52000 * core.LY, priority: 95, label: true,
                                     info: {type: 'spiral', d: 0, radiusLy: 52000}, view: 21.75,
                                     core: 4 * core.horizon(4.297e6),
                                     pos: (out) => out.set(0, 0, 0)}));
        this.sun = fromGalactocentric(SUN_GALACTIC[0], SUN_GALACTIC[1], SUN_GALACTIC[2], 1e6);
        // The point the camera turns around when the level opens: between the Milky Way and Andromeda, so both
        // big spirals are in the picture.
        const middle = this.middle = new THREE.Vector3();
        this.objects.push(object(5, {id: 'local-group', en: 'Local Group', ru: 'Местная группа',
                                     ky: 'Жергиликтүү топ', kind: 'centre', radius: 0, nosearch: true, label: false,
                                     hidden: () => true, pos: (out) => out.copy(middle)}));
    }

    async build() {
        const e = this.engine;
        const tier = core.TIERS[e.tier];
        this.mwFade = {value: 1};
        this.mw = new THREE.Group();
        this.mw.matrixAutoUpdate = false;
        this.mw.matrix.copy(galacticMatrix());
        const mw = makeGalaxy('milky', Math.floor(tier.local * 1.2), 0.001, 2026);
        this.mwMat = particleMaterial(this.mwFade, {maxSize: 30});
        this.mwDustMat = particleMaterial(this.mwFade, {dark: true, maxSize: 30});
        this.mwDisc = galaxyDisc('milky', this.mwFade, 0.001);
        this.discs = [this.mwDisc];
        this.mw.add(this.mwDisc.mesh, particles(mw.stars, this.mwMat), particles(mw.dust, this.mwDustMat));
        this.root.add(this.mw);
        // The big spirals keep a size on the screen at which a spiral can still be seen.
        this.big = [{group: this.mw, turn: galacticMatrix(), pos: new THREE.Vector3(), r: 0.05,
                     mats: [this.mwMat, this.mwDustMat]}];

        let list = await e.data('localgroup.json');
        const fromFile = Array.isArray(list) && list.length > 0;
        if (!fromFile) {
            list = KNOWN.map((k) => ({en: k[0], ru: k[1], ky: k[2], ra: k[3], dec: k[4], dMly: k[5], type: k[6],
                                      r: k[7]}));
        }
        this.mats = [this.mwMat, this.mwDustMat];
        this.glows = [];
        list.forEach((g) => {
            if (/milky/i.test(g.en)) return;
            let pos, ra = g.ra, dec = g.dec;
            const known = KNOWN.find((k) => k[0] === g.en);
            if (ra === undefined && known) { ra = known[3]; dec = known[4]; }
            if (g.x !== undefined) pos = fromGalactocentric(g.x, g.y, g.z, 1e6);
            else pos = scene(radec(ra, dec, g.dMly)).add(this.sun);
            const radiusLy = g.r || (known ? known[7] : 2000);
            const disc = DISCS[g.en];
            if (disc && ra !== undefined) {
                const gal = makeGalaxy(disc[2], Math.floor(tier.local * disc[3]), 0.001, g.en.length * 97);
                const group = new THREE.Group();
                group.matrixAutoUpdate = false;
                const turn = discMatrix(ra, dec, disc[0], disc[1]);
                group.matrix.copy(turn).setPosition(pos);
                // Its own fade: the model gives way to the photograph where there is one.
                const inner = {value: 1};
                const m1 = particleMaterial(inner, {maxSize: 26}), m2 = particleMaterial(inner, {dark: true, maxSize: 26});
                this.big.push({group: group, turn: turn, pos: pos, r: radiusLy / 1e6 * 0.6, mats: [m1, m2], inner: inner,
                               R: radiusLy / 1e6});
                if (g.en === 'Andromeda Galaxy') {
                    const photo = makePhoto(e, ANDROMEDA_PHOTO[0], ra, dec, disc[0]);
                    this.root.add(photo.mesh);
                    this.big[this.big.length - 1].photo = photo;
                }
                if (disc[2] === 'andromeda') this.middle.copy(pos).multiplyScalar(0.5);
                const fade = this.fade;
                this.mats.push(m1, m2);
                // The smooth light of the disc has its own fade: from inside the disc it would be a fog.
                const discFade = {value: 1};
                const smooth = galaxyDisc(disc[2], discFade, 0.001);
                this.discs.push(smooth);
                this.big[this.big.length - 1].disc = {fade: discFade, size: 0.001 * (disc[2] === 'andromeda' ? 1.35 : 0.35),
                                                      inv: turn.clone().invert()};
                group.add(smooth.mesh, particles(gal.stars, m1), particles(gal.dust, m2));
                this.root.add(group);
            }
            if (!disc) {
                // Its own shape of stars, seen from up close; from afar it stays a soft patch.
                const share = /Magell/.test(g.en) ? 0.45 : g.type === 'dSph' ? 0.025 : 0.06;
                const stars = makeDwarf(g.en, g.type, radiusLy, Math.max(250, Math.floor(tier.local * share)), 1e-6);
                const group = new THREE.Group();
                group.matrixAutoUpdate = false;
                const t = TURNS[g.en];
                if (t && ra !== undefined) group.matrix.copy(discMatrix(ra, dec, t[0], t[1]));
                else {
                    const r = random(radiusLy * 13 + g.en.length);
                    group.matrix.makeRotationFromEuler(new THREE.Euler(r() * 6.3, r() * 6.3, r() * 6.3));
                }
                group.matrix.setPosition(pos);
                if (!this.dwarfMat) {
                    this.dwarfMat = particleMaterial(this.fade, {maxSize: 26});
                    this.mats.push(this.dwarfMat);
                }
                group.add(particles(stars, this.dwarfMat));
                this.root.add(group);
            }
            const halo = glow(this.fade, TYPE_COLOR[g.type] || '#e8e0ff', disc ? 0.08 : 0.2, disc ? 3.0 : 2.2);
            halo.position.copy(pos);
            halo.userData.r = radiusLy / 1e6 * (disc ? 1.3 : 1.6);
            halo.userData.R = radiusLy / 1e6;
            halo.userData.dwarf = !disc;
            this.root.add(halo);
            this.glows.push(halo);
            if (disc && ra !== undefined) this.big[this.big.length - 1].halo = halo;
            const d = pos.distanceTo(this.sun) * 1e6;
            this.objects.push(object(5, {
                id: 'lg:' + g.en, en: g.en, ru: g.ru || g.en, ky: g.ky || g.ru || g.en, kind: 'galaxy',
                radius: radiusLy * core.LY, priority: disc ? 85 : Math.max(10, 40 - d / 1e5),
                label: !!disc || d < 1.2e6 || /Magell|NGC 6822|IC 10|M32|M110/.test(g.en),
                info: {type: g.type, d: d, radiusLy: radiusLy}, pos: (out) => out.copy(pos),
                // The camera stops outside the black hole in the middle of Andromeda (1.4e8 suns).
                core: g.en === 'Andromeda Galaxy' ? 4 * core.horizon(1.4e8) : 0,
                // Flown to from about the side of the Earth, where its photograph is seen.
                face: g.en === 'Andromeda Galaxy' ? (out) => out.copy(this.sun).sub(pos).normalize() : undefined
            }));
        });
        this.engine.rebuildIndex();
    }

    update(frame) {
        const e = this.engine;
        this.mwFade.value = frame.w * (1 - e.weights[4]);
        this.mw.visible = this.mwFade.value > 0.002;
        this.mats.forEach((m) => { m.uniforms.pixel.value = e.renderer.getPixelRatio(); });
        // Pixels per scene unit at the distance 1.
        const f = e.height / 2 / Math.tan(e.camera.fov * Math.PI / 360);
        this.big.forEach((b) => {
            const d = Math.max(frame.cam.distanceTo(b.pos), 1e-9);
            const k = Math.min(BOOST_MAX, Math.max(1, SPIRAL_PX / (b.r / d * f)));
            // Inside a big spiral its particles stay specks of light, not a fog over the screen.
            const near = core.smooth(b.r * 0.05, b.r * 1.2, d);
            b.mats.forEach((m, i) => { m.uniforms.maxSize.value = (i ? 4 : 3) + (i ? 26 : 23) * near; });
            // The photograph from afar and from near the line of sight of the Earth; the model elsewhere.
            let shown = 0;
            if (b.photo && b.photo.tex.userData.loaded) {
                shown = photoShare(tmpRel.copy(frame.cam).sub(b.pos), b.photo.toEarth, b.R * k);
                b.photo.place(b.pos, b.R * 2 * k, ANDROMEDA_PHOTO[1], ANDROMEDA_PHOTO[2]);
            }
            if (b.photo) b.photo.uniforms.intensity.value = this.fade.value * shown;
            if (b.inner) b.inner.value = this.fade.value * (1 - shown);
            // The soft light round a big spiral is seen from outside it: from within, it would be a haze over the sky.
            if (b.halo) b.halo.material.uniforms.intensity.value = 0.08 * core.smooth(b.R, b.R * 4, d) * (1 - shown);
            if (b.disc) {
                const local = tmpScale.copy(frame.cam).sub(b.pos).applyMatrix4(b.disc.inv).divideScalar(k);
                const s = b.disc.size;
                // Within the galaxy its own stars draw the disc; the smooth sheet would be a grey veil over half the sky.
                b.disc.fade.value = frame.w * core.smooth(0.8 * s, 6 * s, Math.abs(local.z) +
                    Math.max(0, local.length() - 70 * s)) * core.smooth(b.R * 0.9, b.R * 1.6, d / k) * (1 - shown);
            }
            b.group.matrix.copy(b.turn).scale(tmpScale.setScalar(k)).setPosition(b.pos);
            b.group.matrixWorldNeedsUpdate = true;
        });
        this.glows.forEach((g) => {
            const d = frame.cam.distanceTo(g.position);
            // A dwarf galaxy stays a soft patch of a few pixels, not a point lost among the stars.
            g.scale.setScalar(Math.max(g.userData.r, d * (g.userData.dwarf ? DWARF_PX : 4) / f));
            // Up close a dwarf's own stars show its shape; the patch of light gives way to them.
            if (g.userData.dwarf) g.material.uniforms.intensity.value = 0.2 * core.smooth(g.userData.R * 4, g.userData.R * 30, d);
        });
        return false;
    }
}
