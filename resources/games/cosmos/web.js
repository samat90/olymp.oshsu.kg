/* Level 6: the cosmic web (units: millions of light-years). Real superclusters, voids and walls at their places,
 * a modelled web of filaments, clusters and voids around them, the relic radiation at the edge of the observable
 * Universe (46.5 billion light-years).
 */
import * as THREE from 'three';
import {Level, object, core, glow, radec, scene, random, gauss, fromGalactocentric, SUN_GALACTIC} from './level.js';
import {particleMaterial, particles} from './galaxy.js';
import {CMB} from './shaders.js';
import {FAMOUS} from './near.js';

const EDGE = 46500;

// When data/superclusters.json is not there: [en, ru, ky, kind, ra°, dec°, Mly, radius Mly].
const KNOWN = [
    ['Virgo Cluster', 'Скопление Девы', 'Суй-Сулуу тобу', 'cluster', 187.7, 12.4, 54, 8],
    ['Fornax Cluster', 'Скопление Печи', 'Меш тобу', 'cluster', 54.6, -35.45, 62, 4],
    ['Coma Cluster', 'Скопление Волос Вероники', 'Вероника чачы тобу', 'cluster', 194.95, 27.98, 321, 10],
    ['Perseus Cluster', 'Скопление Персея', 'Персей тобу', 'cluster', 49.95, 41.51, 240, 8],
    ['Centaurus Cluster', 'Скопление Центавра', 'Центавр тобу', 'cluster', 192.2, -41.3, 170, 6],
    ['Norma Cluster', 'Скопление Наугольника', 'Норма тобу', 'cluster', 243.6, -60.9, 220, 6],
    ['Hydra Cluster', 'Скопление Гидры', 'Гидра тобу', 'cluster', 159.2, -27.5, 160, 5],
    ['Great Attractor', 'Великий аттрактор', 'Улуу аттрактор', 'supercluster', 243.0, -55.0, 220, 60],
    ['Laniakea Supercluster', 'Сверхскопление Ланиакея', 'Ланиакея супертобу', 'supercluster', 243.0, -55.0, 250, 260],
    ['Shapley Supercluster', 'Сверхскопление Шепли', 'Шепли супертобу', 'supercluster', 202.0, -31.0, 650, 120],
    ['Perseus-Pisces Supercluster', 'Сверхскопление Персея — Рыб', 'Персей — Балык супертобу', 'supercluster', 30.0, 33.0, 250, 100],
    ['Hercules Supercluster', 'Сверхскопление Геркулеса', 'Геркулес супертобу', 'supercluster', 241.0, 17.7, 500, 80],
    ['Leo Cluster', 'Скопление Льва', 'Арстан тобу', 'cluster', 176.8, 19.8, 330, 6],
    ['Boötes Void', 'Войд Волопаса', 'Өгүз айдоочу боштугу', 'void', 218.0, 46.0, 700, 165],
    ['Local Void', 'Местный войд', 'Жергиликтүү боштук', 'void', 294.0, 15.0, 75, 75],
    ['Sloan Great Wall', 'Великая стена Слоуна', 'Слоундун улуу дубалы', 'wall', 195.0, 1.0, 1000, 690],
    ['CfA2 Great Wall', 'Великая стена CfA2', 'CfA2 улуу дубалы', 'wall', 180.0, 30.0, 300, 250]
];
const KIND_COLOR = {cluster: '#ffd8a8', supercluster: '#c8b4ff', void: '#6a7cff', wall: '#9fd4ff'};

export class WebLevel extends Level {
    constructor(engine, number) {
        super(engine, number);
        this.objects.push(object(6, {id: 'milky-way-web', en: 'Milky Way', ru: 'Млечный Путь', ky: 'Саманчынын жолу',
                                     kind: 'galaxy', radius: 0, priority: 40, label: true, nosearch: true,
                                     redirect: () => engine.find('Milky Way'), hidden: () => engine.weights[5] > 0.4,
                                     info: {}, pos: (out) => out.set(0, 0, 0)}));
        this.objects.push(object(6, {id: 'observable', en: 'Observable Universe', ru: 'Наблюдаемая Вселенная',
                                     ky: 'Байкалуучу Аалам', kind: 'universe', radius: EDGE * 1e6 * core.LY,
                                     priority: 20, label: false, view: 27.0,
                                     info: {radiusLy: EDGE * 1e6}, pos: (out) => out.set(0, 0, 0)}));
        this.sun = fromGalactocentric(SUN_GALACTIC[0], SUN_GALACTIC[1], SUN_GALACTIC[2], 1e6);
    }

    async build() {
        const e = this.engine;
        this.mats = [];
        const list = await e.data('superclusters.json');
        this.web();
        this.labels(Array.isArray(list) && list.length ? list : null);
        this.galaxies();
        this.edge(e);
        this.engine.rebuildIndex();
    }

    toScene() {
        const col = (a) => {
            const q = core.galToEq(a);
            return new THREE.Vector3(q[0], q[2], -q[1]);
        };
        return new THREE.Matrix4().makeBasis(col([1, 0, 0]), col([0, 1, 0]), col([0, 0, 1]));
    }

    /** Nodes (clusters) joined to their nearest neighbours by filaments of galaxies; voids stay empty. */
    web() {
        const tier = core.TIERS[this.engine.tier];
        const rand = random(46500);
        const nodes = [];
        const inner = 4200;
        const nodeCount = Math.floor(tier.web / 60);
        for (let i = 0; i < nodeCount; i++) {
            const r = inner * Math.cbrt(rand());
            const a = rand() * Math.PI * 2, b = Math.acos(2 * rand() - 1);
            nodes.push(new THREE.Vector3(r * Math.sin(b) * Math.cos(a), r * Math.cos(b), r * Math.sin(b) * Math.sin(a)));
        }
        const set = {position: [], size: [], tint: []};
        const push = (p, size, c) => {
            set.position.push(p.x, p.y, p.z);
            set.size.push(size);
            set.tint.push(c[0], c[1], c[2]);
        };
        const per = Math.max(20, Math.floor(tier.web * 0.65 / Math.max(1, nodes.length * 2.2)));
        const p = new THREE.Vector3();
        nodes.forEach((n, i) => {
            // Cluster at the node.
            for (let k = 0; k < per * 0.6; k++) {
                p.set(gauss(rand), gauss(rand), gauss(rand)).multiplyScalar(14).add(n);
                push(p, 5 + rand() * 5, [0.55, 0.47, 0.36]);
            }
            const near = nodes.map((m, j) => [j, m.distanceToSquared(n)]).filter((x) => x[0] !== i)
                .sort((x, y) => x[1] - y[1]).slice(0, 2 + (i % 2));
            near.forEach(([j]) => {
                if (j < i) return;
                const m = nodes[j], len = n.distanceTo(m);
                if (len > 900) return;
                const count = Math.floor(per * Math.min(2, len / 250));
                for (let k = 0; k < count; k++) {
                    const t = rand();
                    p.copy(n).lerp(m, t);
                    const spread = 6 + 18 * Math.sin(Math.PI * t);
                    p.x += gauss(rand) * spread;
                    p.y += gauss(rand) * spread;
                    p.z += gauss(rand) * spread;
                    const blue = 0.7 + rand() * 0.3;
                    push(p, 9 + rand() * 12, [0.19 * blue, 0.22 * blue, 0.32 * blue]);
                }
            });
        });
        // Beyond: a foam of cells to the edge, thinning with distance.
        const far = Math.floor(tier.web * 0.35);
        for (let k = 0; k < far; k++) {
            const r = inner + (EDGE * 0.92 - inner) * Math.pow(rand(), 0.7);
            const a = rand() * Math.PI * 2, b = Math.acos(2 * rand() - 1);
            p.set(r * Math.sin(b) * Math.cos(a), r * Math.cos(b), r * Math.sin(b) * Math.sin(a));
            // Keep points near the walls of cells: a cheap cellular pattern.
            const c = Math.sin(p.x / 900) * Math.sin(p.y / 900) * Math.sin(p.z / 900);
            if (Math.abs(c) > 0.35 && rand() < 0.8) { k--; continue; }
            const redden = r / EDGE;
            push(p, 60 + rand() * 90, [0.8 + 0.2 * redden, 0.7, 1.0 - 0.5 * redden].map((v) => v * 0.16));
        }
        // Its own fade: from inside a galaxy of the close view its stars, not the far web, fill the sky.
        this.webFade = this.webFade || {value: 0};
        const mat = particleMaterial(this.webFade, {maxSize: 22});
        this.mats.push(mat);
        this.webPoints = particles(set, mat);
        this.root.add(this.webPoints);
    }

    labels(list) {
        const items = list || KNOWN.map((k) => ({en: k[0], ru: k[1], ky: k[2], kind: k[3], ra: k[4], dec: k[5], d: k[6],
                                                r: k[7]}));
        this.marks = [];
        items.forEach((s) => {
            let pos;
            if (s.x !== undefined && s.ra === undefined) pos = new THREE.Vector3(s.x, s.y, s.z).applyMatrix4(this.toScene());
            else {
                const k = KNOWN.find((q) => q[0] === s.en);
                const ra = s.ra !== undefined ? s.ra : k && k[4], dec = s.dec !== undefined ? s.dec : k && k[5];
                if (ra === undefined) return;
                pos = scene(radec(ra, dec, s.d || (k && k[6]) || 100)).add(this.sun);
            }
            const kind = s.kind || 'cluster';
            if (kind === 'cluster') {
                const g = glow(this.fade, KIND_COLOR[kind], 0.7, 2.4);
                g.position.copy(pos);
                g.userData.r = Math.max(3, s.r || 5);
                this.root.add(g);
                this.marks.push(g);
            }
            this.objects.push(object(6, {
                id: 'web:' + s.en, en: s.en, ru: s.ru || s.en, ky: s.ky || s.ru || s.en, kind: kind,
                radius: (s.r || 5) * 1e6 * core.LY, priority: kind === 'supercluster' ? 60 : kind === 'void' ? 35 : 45,
                label: true, info: {d: pos.length() * 1e6, radiusLy: (s.r || 5) * 1e6}, pos: (out) => out.copy(pos)
            }));
        });
    }

    /** Famous far galaxies: a soft mark from afar, their real shape when the camera comes (near.js). */
    galaxies() {
        this.galaxyMarks = [];
        FAMOUS.forEach((g) => {
            const [en, ru, ky, ra, dec, mly, kind, diameter, pa, incl, hole] = g;
            const pos = scene(radec(ra, dec, mly)).add(this.sun);
            const type = kind === 'elliptical' || kind === 'cena' ? 'elliptical' : 'spiral';
            const rec = object(6, {
                id: 'web:' + en, en: en, ru: ru, ky: ky, kind: 'galaxy', radius: diameter * 500 * core.LY,
                priority: 50, label: true, labelFrom: 4e24,
                info: {type: type, d: mly * 1e6, radiusLy: diameter * 500},
                galaxy: {ra: ra, dec: dec, diameter: diameter, pa: pa, incl: incl, kind: kind, hole: hole},
                core: hole ? 4 * core.horizon(hole === 'm87' ? 6.5e9 : 5.5e7) : diameter * 500 * core.LY * 0.004,
                pos: (out) => out.copy(pos), face: (out) => out.copy(this.sun).sub(pos).normalize()
            });
            this.objects.push(rec);
            const mark = glow(this.fade, type === 'elliptical' ? '#ffe0b8' : '#d6dcff', 0.6, 2.6);
            mark.position.copy(pos);
            mark.userData.r = diameter / 1000 * 0.5;
            this.root.add(mark);
            this.galaxyMarks.push({mark: mark, object: rec});
        });
    }

    edge(e) {
        this.cmbFade = {value: 0};
        const tex = e.texture('cmb', '#000000');
        this.cmbUniforms = {map: {value: tex}, hasMap: {value: 0}, fade: this.cmbFade};
        this.cmb = new THREE.Mesh(new THREE.SphereGeometry(EDGE, 64, 32), new THREE.ShaderMaterial({
            vertexShader: CMB.vertex, fragmentShader: CMB.fragment, uniforms: this.cmbUniforms, side: THREE.BackSide,
            transparent: true, depthWrite: false, blending: THREE.AdditiveBlending
        }));
        this.cmb.frustumCulled = false;
        this.root.add(this.cmb);
    }

    setTier() {
        if (!this.loaded || !this.webPoints) return;
        this.root.remove(this.webPoints);
        this.webPoints.geometry.dispose();
        this.web(false);
    }

    update(frame) {
        const e = this.engine;
        this.mats.forEach((m) => { m.uniforms.pixel.value = e.renderer.getPixelRatio(); });
        // From inside a galaxy seen up close, the far web and the soft marks of clusters stay faint behind it.
        const veil = 1 - 0.85 * (e.vicinity.veil || 0);
        if (this.webFade) this.webFade.value = this.fade.value * veil;
        this.cmbFade.value = frame.w * core.smooth(26.5, 26.75, frame.logD);
        this.cmbUniforms.hasMap.value = this.cmbUniforms.map.value.userData.loaded ? 1 : 0;
        (this.marks || []).forEach((g) => {
            const d = frame.cam.distanceTo(g.position);
            g.scale.setScalar(Math.max(g.userData.r, d * 0.006));
            // Inside a cluster its glow would cover the whole sky: it shows only from outside.
            // Zoomed in on a galaxy, the soft balls of far clusters would be blots across its sky.
            g.material.uniforms.intensity.value = 0.7 * core.smooth(g.userData.r * 0.6, g.userData.r * 2.5, d) * veil *
                core.smooth(21.8, 23.2, frame.logD);
        });
        (this.galaxyMarks || []).forEach((m) => {
            m.mark.scale.setScalar(Math.max(m.mark.userData.r * 2, frame.cam.distanceTo(m.mark.position) * 0.005));
            m.mark.visible = e.vicinity.fadeOf(m.object) < 0.98;
            m.mark.material.uniforms.intensity.value = 0.6 * veil;
        });
        return false;
    }
}
