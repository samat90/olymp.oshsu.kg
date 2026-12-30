/* Level 5: the Local Group (units: millions of light-years from the centre of the Milky Way). Real distances and
 * directions; the Milky Way, Andromeda and the Triangulum Galaxy as discs of particles turned as the real ones,
 * dwarf galaxies as soft glows.
 */
import * as THREE from 'three';
import {Level, object, core, glow, radec, fromGalactocentric, scene, SUN_GALACTIC} from './level.js';
import {makeGalaxy, particleMaterial, particles, galacticMatrix, galaxyDisc} from './galaxy.js';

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
const TYPE_COLOR = {spiral: '#cfd8ff', elliptical: '#ffe0b0', irregular: '#bcd6ff', dwarf: '#f5e3c0'};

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
        this.big = [{group: this.mw, turn: galacticMatrix(), pos: new THREE.Vector3(), r: 0.05}];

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
                this.big.push({group: group, turn: turn, pos: pos, r: radiusLy / 1e6 * 0.6});
                if (disc[2] === 'andromeda') this.middle.copy(pos).multiplyScalar(0.5);
                const fade = this.fade;
                const m1 = particleMaterial(fade, {maxSize: 26}), m2 = particleMaterial(fade, {dark: true, maxSize: 26});
                this.mats.push(m1, m2);
                const smooth = galaxyDisc(disc[2], fade, 0.001);
                this.discs.push(smooth);
                group.add(smooth.mesh, particles(gal.stars, m1), particles(gal.dust, m2));
                this.root.add(group);
            }
            const halo = glow(this.fade, TYPE_COLOR[g.type] || '#e8e0ff', disc ? 0.08 : 0.2, disc ? 3.0 : 2.2);
            halo.position.copy(pos);
            halo.userData.r = radiusLy / 1e6 * (disc ? 1.3 : 1.6);
            halo.userData.dwarf = !disc;
            this.root.add(halo);
            this.glows.push(halo);
            const d = pos.distanceTo(this.sun) * 1e6;
            this.objects.push(object(5, {
                id: 'lg:' + g.en, en: g.en, ru: g.ru || g.en, ky: g.ky || g.ru || g.en, kind: 'galaxy',
                radius: radiusLy * core.LY, priority: disc ? 85 : Math.max(10, 40 - d / 1e5),
                label: !!disc || d < 1.2e6 || /Magell|NGC 6822|IC 10|M32|M110/.test(g.en),
                info: {type: g.type, d: d, radiusLy: radiusLy}, pos: (out) => out.copy(pos)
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
            b.group.matrix.copy(b.turn).scale(tmpScale.setScalar(k)).setPosition(b.pos);
            b.group.matrixWorldNeedsUpdate = true;
        });
        this.glows.forEach((g) => {
            const d = frame.cam.distanceTo(g.position);
            // A dwarf galaxy stays a soft patch of a few pixels, not a point lost among the stars.
            g.scale.setScalar(Math.max(g.userData.r, d * (g.userData.dwarf ? DWARF_PX : 4) / f));
        });
        return false;
    }
}
