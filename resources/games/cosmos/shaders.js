/* «Код Вселенной»: the shaders. Lighting is done in view space (the camera is at the origin of every pass), the
 * Sun is a real sphere of light: shadows of spheres are the part of its disc that the body hides, so eclipses
 * come out by themselves.
 */

/** Helpers in every shader. pow(x, 2) is undefined for x < 0 and the GPUs of iPhones and Macs return NaN there; one
 * NaN pixel spreads through the bloom over the whole picture, so squares are written as squares. atan(y, x) is
 * undefined at the origin. */
export const MATH = /* glsl */`
float cz_sq(float x) { return x * x; }
float cz_atan(float y, float x) { return atan(y, abs(x) < 1e-20 ? 1e-20 : x); }
`;

/** After the logarithmic depth: the depth comes from gl_FragDepth, so the vertex is kept off the far plane. With the
 * near plane a billionth of the far one, z equals w in 32 bits and some GPUs (Apple's) clip the point away. */
export const CLIP = /* glsl */`gl_Position.z = min(gl_Position.z, gl_Position.w * 0.9999);`;

export const SHADOW = /* glsl */`
float cz_overlap(float rs, float ro, float d) {
    if (d >= rs + ro) return 0.0;
    if (d <= abs(rs - ro)) return ro >= rs ? 1.0 : (ro * ro) / (rs * rs);
    float a = acos(clamp((d * d + rs * rs - ro * ro) / (2.0 * d * rs), -1.0, 1.0));
    float b = acos(clamp((d * d + ro * ro - rs * rs) / (2.0 * d * ro), -1.0, 1.0));
    float k = max(0.0, (-d + rs + ro) * (d + rs - ro) * (d - rs + ro) * (d + rs + ro));
    float lens = rs * rs * a + ro * ro * b - 0.5 * sqrt(k);
    return clamp(lens / (3.14159265 * rs * rs), 0.0, 1.0);
}
// The share of the Sun's disc seen from p when a sphere (centre occ, radius occR) may stand in the way.
float cz_sun(vec3 p, vec3 sun, float sunR, vec3 occ, float occR) {
    if (occR <= 0.0) return 1.0;
    vec3 ts = sun - p;
    vec3 to = occ - p;
    float ds = length(ts);
    float dO = length(to);
    if (dot(ts, to) <= 0.0 || dO >= ds) return 1.0;
    vec3 a = ts / ds;
    vec3 b = to / dO;
    float d = atan(length(cross(a, b)), dot(a, b));
    float rs = asin(min(1.0, sunR / ds));
    float ro = asin(min(1.0, occR / dO));
    return 1.0 - cz_overlap(rs, ro, d);
}
`;

const VERT_SURFACE = /* glsl */`
varying vec2 vUv;
varying vec3 vNormal;
varying vec3 vPos;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPos = mv.xyz;
    vNormal = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`;

const FRAG_HEAD = /* glsl */`
varying vec2 vUv;
varying vec3 vNormal;
varying vec3 vPos;
uniform vec3 sunPos;
uniform float sunR;
uniform vec3 occ0;
uniform float occ0R;
uniform vec3 occ1;
uniform float occ1R;
uniform float fade;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${SHADOW}
float cz_light(vec3 p) {
    return cz_sun(p, sunPos, sunR, occ0, occ0R) * cz_sun(p, sunPos, sunR, occ1, occ1R);
}
`;

const FRAG_TAIL = /* glsl */`
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
`;

/** The Earth: day map, city lights at night, glint of the oceans, the Moon's shadow. */
export const EARTH = {
    vertex: VERT_SURFACE,
    fragment: /* glsl */`
${FRAG_HEAD}
uniform sampler2D dayMap;
uniform sampler2D nightMap;
uniform sampler2D specMap;
uniform sampler2D cloudMap;
uniform float cloudShift;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 L = normalize(sunPos - vPos);
    vec3 V = normalize(-vPos);
    float ndl = dot(N, L);
    float light = cz_light(vPos);
    vec3 day = texture2D(dayMap, vUv).rgb;
    vec3 night = texture2D(nightMap, vUv).rgb;
    float ocean = texture2D(specMap, vUv).r;
    float cloud = texture2D(cloudMap, vUv + vec2(cloudShift, 0.0)).r;
    float lit = smoothstep(-0.08, 0.25, ndl) * light;
    float sunlit = max(ndl, 0.0) * light;
    // The deep blue of the oceans and the blue haze of the air over the day side.
    vec3 surface = day + ocean * vec3(0.004, 0.018, 0.05);
    vec3 color = surface * (0.015 + 1.55 * sunlit) * (1.0 - 0.55 * cloud * lit);
    float ndv = max(dot(N, V), 0.0);
    color += vec3(0.03, 0.08, 0.2) * pow(1.0 - ndv, 1.4) * sunlit;
    // A warm band where the day ends.
    float dusk = exp(-cz_sq(ndl * 5.0)) * light;
    color += day * vec3(0.35, 0.12, 0.02) * dusk;
    vec3 H = normalize(L + V);
    float nh = max(dot(N, H), 0.0);
    float glint = (pow(nh, 420.0) * 1.3 + pow(nh, 36.0) * 0.06) * ocean * (1.0 - cloud) * sunlit;
    color += vec3(1.0, 0.88, 0.7) * glint;
    // City lights follow the night side, not the Moon's shadow: they do not come on during an eclipse.
    float dark = 1.0 - smoothstep(-0.2, 0.1, ndl);
    color += night * vec3(1.0, 0.78, 0.45) * dark * 2.2 * (1.0 - 0.7 * cloud);
    gl_FragColor = vec4(color * fade, fade);
${FRAG_TAIL}
}
`
};

/** Clouds: a shell over the Earth, lit by the Sun and darkened by the shadows. */
export const CLOUDS = {
    vertex: VERT_SURFACE,
    fragment: /* glsl */`
${FRAG_HEAD}
uniform sampler2D cloudMap;
uniform float cloudShift;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 L = normalize(sunPos - vPos);
    float ndl = dot(N, L);
    float c = texture2D(cloudMap, vUv + vec2(cloudShift, 0.0)).r;
    float light = cz_light(vPos);
    float lit = max(ndl, 0.0) * light;
    vec3 color = vec3(1.0) * (0.01 + 1.45 * lit) + vec3(0.3, 0.12, 0.03) * exp(-cz_sq(ndl * 5.0)) * light;
    float a = smoothstep(0.12, 0.85, c) * 0.92;
    gl_FragColor = vec4(color * fade, a * fade);
${FRAG_TAIL}
}
`
};

/** The thin air seen at the limb: blue on the day side, orange at the terminator. */
export const ATMOSPHERE = {
    vertex: VERT_SURFACE,
    fragment: /* glsl */`
${FRAG_HEAD}
uniform vec3 airColor;
uniform vec3 duskColor;
uniform float strength;
uniform float outer;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 V = normalize(-vPos);
    vec3 L = normalize(sunPos - vPos);
    float ndv = dot(N, V);
    float rim = outer > 0.5 ? pow(clamp(1.0 + ndv, 0.0, 1.0), 4.0) : pow(1.0 - clamp(ndv, 0.0, 1.0), 2.6);
    float ndl = dot(N, L);
    float side = smoothstep(-0.35, 0.45, ndl);
    float dusk = exp(-cz_sq(ndl * 3.5));
    float light = cz_light(vPos);
    vec3 color = (airColor * side + duskColor * dusk * 0.7) * rim * strength * light;
    gl_FragColor = vec4(color * fade, 1.0);
${FRAG_TAIL}
}
`
};

/** A planet or a moon with a map: diffuse light, a dim limb of its own air, shadows, the reddish umbra. */
export const PLANET = {
    vertex: VERT_SURFACE,
    fragment: /* glsl */`
${FRAG_HEAD}
uniform sampler2D map;
uniform vec3 tint;
uniform vec3 rimColor;
uniform float rimStrength;
uniform vec3 umbra;
uniform float ambient;
void main() {
    #include <logdepthbuf_fragment>
    vec3 N = normalize(vNormal);
    vec3 L = normalize(sunPos - vPos);
    vec3 V = normalize(-vPos);
    float ndl = dot(N, L);
    float light = cz_light(vPos);
    vec3 base = texture2D(map, vUv).rgb * tint;
    // Dusty surfaces stay bright up to the limb (a little of the Moon's look).
    float diffuse = max(ndl, 0.0);
    diffuse = mix(diffuse, sqrt(diffuse), 0.25);
    vec3 color = base * (ambient + 1.6 * diffuse * light);
    color += base * umbra * (1.0 - light) * smoothstep(-0.1, 0.3, ndl);
    float rim = pow(1.0 - max(dot(N, V), 0.0), 3.0) * smoothstep(-0.2, 0.4, ndl) * light;
    color += rimColor * rim * rimStrength;
    gl_FragColor = vec4(color * fade, fade);
${FRAG_TAIL}
}
`
};

/** Saturn's rings: a radial strip, lit from both faces, the planet's shadow across them. */
export const RINGS = {
    vertex: /* glsl */`
varying vec3 vPos;
varying float vR;
uniform float inner;
uniform float outerR;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vR = (length(position.xy) - inner) / (outerR - inner);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPos = mv.xyz;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vPos;
varying float vR;
uniform sampler2D map;
uniform vec3 sunPos;
uniform float sunR;
uniform vec3 occ0;
uniform float occ0R;
uniform float fade;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${SHADOW}
void main() {
    #include <logdepthbuf_fragment>
    vec4 c = texture2D(map, vec2(clamp(vR, 0.0, 1.0), 0.5));
    float light = cz_sun(vPos, sunPos, sunR, occ0, occ0R);
    vec3 color = c.rgb * (0.03 + 1.3 * light);
    gl_FragColor = vec4(color * fade, c.a * fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

export const NOISE = /* glsl */`
vec3 cz_hash(vec3 p) {
    p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
    return -1.0 + 2.0 * fract(sin(p) * 43758.5453123);
}
float cz_noise(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    vec3 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(dot(cz_hash(i), f), dot(cz_hash(i + vec3(1, 0, 0)), f - vec3(1, 0, 0)), u.x),
                   mix(dot(cz_hash(i + vec3(0, 1, 0)), f - vec3(0, 1, 0)),
                       dot(cz_hash(i + vec3(1, 1, 0)), f - vec3(1, 1, 0)), u.x), u.y),
               mix(mix(dot(cz_hash(i + vec3(0, 0, 1)), f - vec3(0, 0, 1)),
                       dot(cz_hash(i + vec3(1, 0, 1)), f - vec3(1, 0, 1)), u.x),
                   mix(dot(cz_hash(i + vec3(0, 1, 1)), f - vec3(0, 1, 1)),
                       dot(cz_hash(i + vec3(1, 1, 1)), f - vec3(1, 1, 1)), u.x), u.y), u.z);
}
float cz_fbm(vec3 p) {
    float s = 0.0, a = 0.5;
    for (int i = 0; i < 4; i++) { s += a * cz_noise(p); p *= 2.03; a *= 0.5; }
    return s;
}
`;

/** The Sun: boiling granules, darker limb, a hot white core for the bloom. */
export const SUN = {
    vertex: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vLocal = normalize(position);
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPos = mv.xyz;
    vNormal = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vNormal;
varying vec3 vPos;
varying vec3 vLocal;
uniform float time;
uniform float fade;
uniform sampler2D map;
uniform float hasMap;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    float mu = max(dot(normalize(vNormal), normalize(-vPos)), 0.0);
    float limb = 1.0 - 0.62 * (1.0 - mu) - 0.2 * (1.0 - mu * mu);
    float g = cz_fbm(vLocal * 22.0 + vec3(time * 0.02, time * 0.015, -time * 0.01));
    float spots = smoothstep(0.42, 0.55, cz_fbm(vLocal * 3.0 + 7.0));
    float cells = 0.82 + 0.35 * g - 0.5 * spots;
    vec3 hot = vec3(1.0, 0.78, 0.5);
    vec3 warm = vec3(0.95, 0.38, 0.08);
    vec3 color = mix(warm, hot, limb) * cells;
    if (hasMap > 0.5) {
        vec2 uv = vec2(cz_atan(vLocal.z, -vLocal.x) / 6.2831853 + 0.5, asin(clamp(vLocal.y, -1.0, 1.0)) / 3.14159265 + 0.5);
        color = mix(color, texture2D(map, uv).rgb * 1.6 * cells, 0.35);
    }
    gl_FragColor = vec4(color * limb * 1.9 * fade, fade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** A soft glow on a camera-facing quad (the corona, distant planets, galaxies, nebulae). */
export const GLOW = {
    vertex: /* glsl */`
varying vec2 vUv;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vUv = uv * 2.0 - 1.0;
    vec4 mv = modelViewMatrix * vec4(0.0, 0.0, 0.0, 1.0);
    vec2 scale = vec2(length(modelMatrix[0].xyz), length(modelMatrix[1].xyz));
    mv.xy += position.xy * scale;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec2 vUv;
uniform vec3 color;
uniform float intensity;
uniform float fade;
uniform float power;
uniform float rays;
uniform float time;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    float r = length(vUv);
    if (r > 1.0) discard;
    float g = pow(max(0.0, 1.0 - r), power);
    float a = rays > 0.0 ? cz_atan(vUv.y, vUv.x) : 0.0;
    float streak = rays > 0.0 ? (0.75 + 0.25 * sin(a * 12.0 + time * 0.05) * sin(a * 7.0 - time * 0.03)) : 1.0;
    vec3 c = color * g * streak * intensity * fade;
    gl_FragColor = vec4(c, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/**
 * Stars as points: brightness and size from the absolute magnitude and the distance to the camera at this very
 * frame, so flying among the stars changes the sky. Proper motion moves them with the clock.
 */
export const STARS = {
    vertex: /* glsl */`
attribute float absmag;
attribute vec3 tint;
attribute vec3 velocity;
uniform float years;
uniform float pixel;
uniform float limit;
uniform float gain;
uniform float fade;
uniform vec4 hide;
uniform float hideK;
varying vec3 vColor;
varying float vSpike;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec3 p = position + velocity * years;
    // The stars a close view draws itself (a system of stars seen from inside it) leave the catalogue's points.
    float shown = 1.0 - hideK * (1.0 - smoothstep(hide.w * 0.8, hide.w, length(p - hide.xyz)));
    if (shown < 0.002) { gl_PointSize = 0.0; gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    float pc = max(length(mv.xyz) / 3.26156, 1e-6);
    float m = absmag + 5.0 * log(pc / 10.0) / 2.302585;
    float flux = pow(10.0, -0.4 * (m - limit));
    if (flux < 0.03) { gl_PointSize = 0.0; gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
    float size = clamp(2.4 * pow(flux, 0.3), 2.0, 26.0);
    float bright = clamp(flux * 0.35, 0.0, 1.0) * smoothstep(0.03, 0.4, flux);
    vColor = tint * (bright + 0.4 * max(0.0, log(max(flux, 1.0)))) * gain * fade * shown;
    vSpike = smoothstep(30.0, 300.0, flux);
    gl_PointSize = size * pixel * (1.0 + vSpike * 2.5);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vColor;
varying float vSpike;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float k = 1.0 + vSpike * 2.5;
    float core = exp(-r2 * 14.0 * k * k);
    float halo = exp(-sqrt(r2) * 5.0 * k) * 0.35;
    float spikes = (exp(-abs(c.x) * 60.0) * exp(-abs(c.y) * 3.0) + exp(-abs(c.y) * 60.0) * exp(-abs(c.x) * 3.0)) * vSpike;
    gl_FragColor = vec4(vColor * (core + halo + spikes * 0.6), 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/**
 * The smooth light of a spiral galaxy on its own plane (units: thousands of light-years): bulge, bar, exponential
 * disc, logarithmic arms with clumps of young stars, dust lanes on the inner edge of the arms. The particles add
 * single stars over it.
 */
export const DISC = {
    vertex: /* glsl */`
varying vec2 vPlane;
varying vec3 vNormal;
varying vec3 vPos;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vPlane = position.xy;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vPos = mv.xyz;
    vNormal = normalize(normalMatrix * vec3(0.0, 0.0, 1.0));
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec2 vPlane;
varying vec3 vNormal;
varying vec3 vPos;
uniform float fade;
uniform float spin;
uniform float arms;
uniform float armK;
uniform float bar;
uniform float barAngle;
uniform float armWeight;
uniform float flocculent;
uniform float gain;
uniform vec3 coreColor;
uniform vec3 diskColor;
uniform vec3 armColor;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec2 p = vPlane;
    float r = length(p);
    if (r > 62.0) discard;
    float theta = cz_atan(p.y, p.x) + spin * 0.767 / max(r, 0.3);
    float bulge = exp(-r / 1.3) * 0.65 + exp(-cz_sq(r / 4.5)) * 0.4;
    vec2 q = vec2(cos(-barAngle) * p.x - sin(-barAngle) * p.y, sin(-barAngle) * p.x + cos(-barAngle) * p.y);
    float barLight = bar * exp(-cz_sq(q.x / 6.5) - cz_sq(q.y / 2.0)) * 0.9;
    float disk = exp(-r / 9.5);
    float armLight = 0.0, dust = 0.0;
    for (int i = 0; i < 6; i++) {
        if (float(i) >= arms) break;
        float base = flocculent > 0.5 ? 6.0 : 14.0 * pow(1.5, mod(float(i), 4.0));
        float along = 3.14159265 + log(max(r, 0.5) / base) / armK + (flocculent > 0.5 ? float(i) * 1.05 : 0.0);
        float d = mod(theta - along + 3.14159265, 6.2831853) - 3.14159265;
        float w = (1.1 + 0.05 * r) / (armK * max(r, 1.0));
        float major = (flocculent > 0.5 || mod(float(i), 2.0) < 0.5) ? 1.0 : 0.55;
        armLight += exp(-cz_sq(d / w)) * major;
        dust += exp(-cz_sq((d + w * 0.8) / (w * 0.3))) * major;
    }
    float ring = smoothstep(7.0, 11.0, r) * smoothstep(60.0, 40.0, r);
    vec3 dir = vec3(p * 0.35, 0.0);
    float clumps = cz_fbm(dir + vec3(0.0, 0.0, 1.7));
    float knots = smoothstep(0.62, 0.8, cz_fbm(dir * 3.1 + 9.0));
    armLight *= ring * (0.45 + 1.1 * clumps);
    dust *= ring * (0.6 + 0.6 * cz_fbm(dir * 2.3 + 4.0));
    float edge = smoothstep(62.0, 38.0, r);
    vec3 color = coreColor * (bulge + barLight)
               + diskColor * disk * edge * 1.1
               + armColor * armLight * disk * armWeight * 2.4 * edge
               + vec3(1.0, 0.35, 0.55) * knots * armLight * disk * armWeight * 3.0 * edge;
    color *= 1.0 - clamp(dust * 0.75, 0.0, 0.85) * smoothstep(1.5, 6.0, r);
    // Seen from the side the disc piles up its light, but a thin sheet must not flash: soften the edge-on view.
    float ndv = abs(dot(normalize(vNormal), normalize(-vPos)));
    color *= mix(0.55, 1.0, smoothstep(0.0, 0.35, ndv));
    gl_FragColor = vec4(color * gain * fade, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Clouds of particles (galaxies, the cosmic web): size in world units, faint when the camera is inside them. */
export const PARTICLES = {
    vertex: /* glsl */`
attribute float size;
attribute vec3 tint;
uniform float pixel;
uniform float fade;
uniform float spin;
uniform float maxSize;
varying vec3 vColor;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec3 p = position;
    if (spin != 0.0) {
        // Flat rotation curve: 0.767 thousand light-years per million years at every radius.
        float r = max(length(p.xy), 0.3);
        float a = -spin * 0.767 / r;
        float c = cos(a), s = sin(a);
        p.xy = vec2(c * p.x - s * p.y, s * p.x + c * p.y);
    }
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    float d = max(-mv.z, 1e-6);
    float px = size * pixel * 500.0 / d;
    float shown = clamp(px, 0.0, maxSize);
    // A point bigger than its limit spreads its light: dimmer, so walls of particles do not burn white.
    vAlpha = fade * clamp(px / max(shown, 1e-3), 0.0, 1.0) * clamp(shown / 1.2, 0.0, 1.0);
    vAlpha *= px > maxSize ? maxSize / px : 1.0;
    vColor = tint;
    gl_PointSize = max(shown, 1.0);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vColor;
varying float vAlpha;
uniform float dark;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    vec2 c = gl_PointCoord * 2.0 - 1.0;
    float r2 = dot(c, c);
    if (r2 > 1.0) discard;
    float g = exp(-r2 * 4.0);
    if (dark > 0.5) gl_FragColor = vec4(vec3(0.0), g * vAlpha * 0.22);
    else gl_FragColor = vec4(vColor * g * vAlpha, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The sky around the Solar System: a panorama in galactic coordinates, or a band drawn by noise. */
export const SKY = {
    vertex: /* glsl */`
varying vec3 vDir;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vDir = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
varying vec3 vDir;
uniform sampler2D map;
uniform float hasMap;
uniform mat3 toGalactic;
uniform float fade;
uniform float gain;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 g = toGalactic * normalize(vDir);
    float l = cz_atan(g.y, g.x);
    float b = asin(clamp(g.z, -1.0, 1.0));
    vec3 color;
    if (hasMap > 0.5) {
        vec2 uv = vec2(fract(0.5 - l / 6.2831853), 0.5 + b / 3.14159265);
        color = texture2D(map, uv).rgb;
    } else {
        float centre = exp(-cz_sq(l / 1.2));
        float width = 0.09 + 0.12 * centre;
        float band = exp(-cz_sq(b / width));
        float n = cz_fbm(normalize(g) * 9.0);
        float dust = smoothstep(0.0, 0.25, cz_fbm(normalize(g) * 14.0 + 3.0)) * exp(-cz_sq(b / 0.035));
        color = mix(vec3(0.55, 0.6, 0.75), vec3(1.0, 0.78, 0.55), centre) * band * (0.55 + 0.6 * n) * (1.0 - 0.75 * dust);
        color += vec3(0.25, 0.28, 0.4) * 0.05;
        color *= 0.5;
    }
    gl_FragColor = vec4(color * gain * fade, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** Lines (orbits, paths of programs): fade with distance from the camera so near parts stand out. */
export const LINES = {
    vertex: /* glsl */`
uniform float fade;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_vertex>
void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vAlpha = fade;
    gl_Position = projectionMatrix * mv;
    #include <logdepthbuf_vertex>
    ${CLIP}
}
`,
    fragment: /* glsl */`
uniform vec3 color;
uniform float opacity;
varying float vAlpha;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
void main() {
    #include <logdepthbuf_fragment>
    gl_FragColor = vec4(color, opacity * vAlpha);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};

/** The relic radiation at the edge of the observable Universe (inside of a sphere). */
export const CMB = {
    vertex: SKY.vertex,
    fragment: /* glsl */`
varying vec3 vDir;
uniform sampler2D map;
uniform float hasMap;
uniform float fade;
#include <common>
${MATH}
#include <logdepthbuf_pars_fragment>
${NOISE}
void main() {
    #include <logdepthbuf_fragment>
    vec3 d = normalize(vDir);
    float t;
    if (hasMap > 0.5) {
        vec2 uv = vec2(cz_atan(d.z, d.x) / 6.2831853 + 0.5, asin(clamp(d.y, -1.0, 1.0)) / 3.14159265 + 0.5);
        t = dot(texture2D(map, uv).rgb, vec3(0.5, 0.3, 0.2)) * 2.0 - 1.0;
    } else {
        t = cz_fbm(d * 7.0) * 1.3 + 0.35 * cz_noise(d * 31.0);
    }
    vec3 cold = vec3(0.05, 0.18, 0.55);
    vec3 mid = vec3(0.75, 0.62, 0.35);
    vec3 hot = vec3(0.85, 0.22, 0.06);
    vec3 color = t < 0.0 ? mix(mid, cold, clamp(-t * 1.6, 0.0, 1.0)) : mix(mid, hot, clamp(t * 1.6, 0.0, 1.0));
    gl_FragColor = vec4(color * 0.55 * fade, 1.0);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
}
`
};
