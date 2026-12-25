/* Level 1: the Earth and the Moon (units: thousands of km). Real positions and rotation from Astronomy Engine,
 * city lights at night, ocean glint, clouds, air at the limb, the shadows that make eclipses.
 */
import * as THREE from 'three';
import {Level, object, line, orient, astro, toView} from './level.js';
import {EARTH, CLOUDS, ATMOSPHERE, PLANET} from './shaders.js';

const A = window.Astronomy;
const PER_AU = 149597.8707;       // thousands of km in one au
export const R_EARTH = 6.371;
export const R_MOON = 1.7374;
export const R_SUN = 696.34;

function surface(shader, uniforms, extra) {
    return new THREE.ShaderMaterial(Object.assign({
        vertexShader: shader.vertex, fragmentShader: shader.fragment, uniforms: uniforms
    }, extra || {}));
}

export function lightUniforms(fade) {
    return {
        sunPos: {value: new THREE.Vector3()}, sunR: {value: 1}, occ0: {value: new THREE.Vector3()},
        occ0R: {value: 0}, occ1: {value: new THREE.Vector3()}, occ1R: {value: 0}, fade: fade
    };
}

export class EarthLevel extends Level {
    constructor(engine, number) {
        super(engine, number);
        this.moon = new THREE.Vector3();
        this.sun = new THREE.Vector3();
        this.orbitAt = null;
        const self = this;
        this.objects = [
            object(1, {id: 'earth', en: 'Earth', ru: 'Земля', ky: 'Жер', kind: 'planet', radius: R_EARTH * 1e6,
                       priority: 90, label: true, info: {mass: 5.972e24, radius: 6371, period: 365.256, day: 23.934},
                       pos: (out) => out.set(0, 0, 0)}),
            object(1, {id: 'moon', en: 'Moon', ru: 'Луна', ky: 'Ай', kind: 'moon', radius: R_MOON * 1e6, priority: 80,
                       label: true, info: {mass: 7.342e22, radius: 1737.4, period: 27.322},
                       pos: (out) => out.copy(self.moon)}),
            object(1, {id: 'iss-orbit', en: 'ISS orbit', ru: 'Орбита МКС', ky: 'ЭКС орбитасы', kind: 'orbit',
                       radius: 0, priority: 10, label: true, labelFrom: 6e7, info: {height: 420, period: 92.7},
                       pos: (out) => out.set(R_EARTH + 0.42, 0, 0)}),
            object(1, {id: 'geo-orbit', en: 'Geostationary orbit', ru: 'Геостационарная орбита',
                       ky: 'Геостационардык орбита', kind: 'orbit', radius: 0, priority: 12, label: true,
                       labelFrom: 4e8, info: {height: 35786, period: 1436.07},
                       pos: (out) => out.set(0, 0, 42.164)})
        ];
    }

    async build() {
        const e = this.engine, seg = this.segments();
        this.earthUniforms = Object.assign(lightUniforms(this.fade), {
            dayMap: {value: e.texture('earth_day', '#28508a')}, nightMap: {value: e.texture('earth_night', '#000000')},
            specMap: {value: e.texture('earth_spec', '#000000', true)},
            cloudMap: {value: e.texture('earth_clouds', '#000000', true)}, cloudShift: {value: 0}
        });
        this.earth = new THREE.Mesh(new THREE.SphereGeometry(R_EARTH, seg, seg / 2), surface(EARTH, this.earthUniforms));
        this.root.add(this.earth);

        this.cloudUniforms = Object.assign(lightUniforms(this.fade), {
            cloudMap: this.earthUniforms.cloudMap, cloudShift: this.earthUniforms.cloudShift
        });
        this.clouds = new THREE.Mesh(new THREE.SphereGeometry(R_EARTH * 1.006, seg, seg / 2),
            surface(CLOUDS, this.cloudUniforms, {transparent: true, depthWrite: false}));
        this.earth.add(this.clouds);

        const air = (outer) => Object.assign(lightUniforms(this.fade), {
            airColor: {value: new THREE.Color(0.16, 0.4, 1.0)}, duskColor: {value: new THREE.Color(1.0, 0.42, 0.12)},
            strength: {value: outer ? 0.75 : 0.85}, outer: {value: outer ? 1 : 0}
        });
        this.airUniforms = [air(false), air(true)];
        this.air = new THREE.Mesh(new THREE.SphereGeometry(R_EARTH * 1.012, seg, seg / 2),
            surface(ATMOSPHERE, this.airUniforms[0], {transparent: true, depthWrite: false,
                                                     blending: THREE.AdditiveBlending}));
        this.halo = new THREE.Mesh(new THREE.SphereGeometry(R_EARTH * 1.045, seg, seg / 2),
            surface(ATMOSPHERE, this.airUniforms[1], {transparent: true, depthWrite: false, side: THREE.BackSide,
                                                     blending: THREE.AdditiveBlending}));
        this.root.add(this.air, this.halo);

        this.moonUniforms = Object.assign(lightUniforms(this.fade), {
            map: {value: e.texture('moon', '#8a8a8a')}, tint: {value: new THREE.Color(1, 1, 1)},
            rimColor: {value: new THREE.Color(0, 0, 0)}, rimStrength: {value: 0},
            umbra: {value: new THREE.Color(0.32, 0.07, 0.02)}, ambient: {value: 0.004}
        });
        this.moonMesh = new THREE.Mesh(new THREE.SphereGeometry(R_MOON, seg, seg / 2), surface(PLANET, this.moonUniforms));
        this.root.add(this.moonMesh);

        const iss = [], geo = [];
        const tilt = 51.6 * Math.PI / 180;
        for (let i = 0; i < 128; i++) {
            const a = i / 128 * Math.PI * 2, r = R_EARTH + 0.42;
            iss.push(new THREE.Vector3(r * Math.cos(a), r * Math.sin(a) * Math.sin(tilt), -r * Math.sin(a) * Math.cos(tilt)));
            geo.push(new THREE.Vector3(42.164 * Math.cos(a), 0, -42.164 * Math.sin(a)));
        }
        this.root.add(line(iss, this.fade, '#7fd1ff', 0.28, true), line(geo, this.fade, '#9aa7ff', 0.22, true));
    }

    segments() {
        return {low: 64, medium: 96, high: 128}[this.engine.tier] || 96;
    }

    moonOrbit(date) {
        if (this.orbitLine) {
            this.root.remove(this.orbitLine);
            this.orbitLine.geometry.dispose();
        }
        const points = [];
        for (let i = 0; i <= 120; i++) {
            const d = new Date(date.getTime() + (i / 120 - 0.5) * 27.32 * 86400000);
            points.push(astro(A.GeoMoon(A.MakeTime(d)), PER_AU));
        }
        this.orbitLine = line(points, this.fade, '#c9d3e0', 0.22, false);
        this.root.add(this.orbitLine);
        this.orbitAt = date.getTime();
    }

    update(frame) {
        const date = frame.date, time = A.MakeTime(date), e = this.engine;
        astro(A.GeoMoon(time), PER_AU, this.moon);
        astro(A.GeoVector('Sun', time, true), PER_AU, this.sun);
        orient(this.earth, A.RotationAxis('Earth', time));
        orient(this.moonMesh, A.RotationAxis('Moon', time));
        this.moonMesh.position.copy(this.moon);
        this.earthUniforms.cloudShift.value = (date.getTime() / 86400000 / 23) % 1;
        if (this.orbitAt === null || Math.abs(date.getTime() - this.orbitAt) > 86400000) this.moonOrbit(date);

        this.root.updateMatrixWorld(true);
        const sunV = toView(e, frame, this.sun, new THREE.Vector3());
        const earthV = toView(e, frame, new THREE.Vector3(), new THREE.Vector3());
        const moonV = toView(e, frame, this.moon, new THREE.Vector3());
        const lit = (u, occ, occR) => {
            u.sunPos.value.copy(sunV);
            u.sunR.value = R_SUN;
            u.occ0.value.copy(occ);
            u.occ0R.value = occR;
        };
        lit(this.earthUniforms, moonV, R_MOON);
        lit(this.cloudUniforms, moonV, R_MOON);
        this.airUniforms.forEach((u) => lit(u, moonV, R_MOON));
        lit(this.moonUniforms, earthV, R_EARTH);
        this.engine.sunDirection = this.sun.clone().normalize();
    }
}
