/* Tests of the scenarios of «Код Вселенной» that need no WebGL: every real event is found and described in both
 * languages, every model has its module, its captions and a sane contract, and the shaders keep away from what
 * breaks on the GPUs of iPhones.
 *
 *     node scripts/dev/test_cosmos_scenarios.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const {register} = require('node:module');
const {pathToFileURL} = require('url');

const root = path.join(__dirname, '..', '..');
const dir = path.join(root, 'resources', 'games', 'cosmos');
const vendor = pathToFileURL(path.join(dir, 'vendor', 'three')).href;

// The page maps the bare 'three' through an import map; here a resolve hook does the same.
register('data:text/javascript,' + encodeURIComponent(`
export async function resolve(spec, ctx, next) {
    if (spec === 'three') return {url: '${vendor}/three.module.min.js', shortCircuit: true};
    if (spec.startsWith('three/addons/')) return {url: '${vendor}/addons/' + spec.slice(13), shortCircuit: true};
    return next(spec, ctx);
}`));

global.window = global;
global.Cosmos = {core: require(path.join(dir, 'core.js'))};
global.Astronomy = require(path.join(dir, 'vendor', 'astronomy', 'astronomy.min.js'));

const load = (name) => import(pathToFileURL(path.join(dir, name)).href);

test('every real event is found after a date and described in Russian and Kyrgyz', async () => {
    const {EVENTS, findEvent} = await load('events.js');
    assert.ok(EVENTS.length >= 12);
    for (const from of [Date.UTC(2027, 0, 1), Date.UTC(2031, 5, 15)]) {
        for (const e of EVENTS) {
            assert.ok(e.ru && e.ky, e.id);
            for (const lang of ['ru', 'ky']) {
                const ev = findEvent(global.Astronomy, e.id, from, lang);
                assert.ok(ev, e.id + ' ' + lang);
                assert.ok(ev.text.length > 40 && ev.text.length < 330, e.id + ': ' + ev.text);
                assert.ok(!/undefined|NaN|null|Infinity/.test(ev.text), e.id + ': ' + ev.text);
                assert.ok(Number.isFinite(ev.at) && Number.isFinite(ev.log) && ev.rate > 0, e.id);
                assert.ok(ev.at > from - 60 * 86400000, e.id + ' is after the date');
                if (ev.dir) assert.ok(Math.abs(ev.dir.length() - 1) < 0.3 || ev.dir.length() > 0.1, e.id);
                assert.ok(ev.focus, e.id);
            }
        }
    }
});

test('the known events come out on their real dates', async () => {
    const {findEvent} = await load('events.js');
    const A = global.Astronomy;
    const day = (ms) => new Date(ms + 6 * 3600000).toISOString().slice(0, 10);
    const at = (id) => findEvent(A, id, Date.UTC(2027, 0, 1), 'ru');
    // The transit of Mercury of 13 November 2032 and the transit of Venus of 11 December 2117.
    assert.ok(at('mercury').text.includes('13 ноября 2032'), at('mercury').text);
    assert.ok(at('venus').text.includes('2117'), at('venus').text);
    // The great conjunction of Jupiter and Saturn of 2040.
    assert.ok(at('conjunction').text.includes('2040'), at('conjunction').text);
    // The annular eclipse of 6 February 2027 (the clock starts 30 minutes before its peak).
    assert.strictEqual(day(at('solar').at + 30 * 60000), '2027-02-06');
    assert.ok(!/\.\./.test(at('solar').text), at('solar').text);
    assert.ok(at('solar').text.startsWith('Кольцеобразное'), at('solar').text);
    // A penumbral eclipse of the Moon is skipped: it can hardly be seen.
    assert.ok(/Полное|Частное/.test(at('lunar').text), at('lunar').text);
    // Osh time: the equinox of 20 March 2027, 20:24 UTC falls on 21 March there.
    assert.ok(at('equinox').text.startsWith('Весеннее равноденствие 21 марта 2027, 02:24'), at('equinox').text);
});

test('every model has its module, captions in both languages and the contract of the theatre', async () => {
    const {SIMS} = await load('scenarios.js');
    assert.strictEqual(new Set(SIMS.map((s) => s.id)).size, SIMS.length);
    const template = fs.readFileSync(path.join(root, 'templates', 'games', 'cosmos', 'play.html'), 'utf8');
    for (const meta of SIMS) {
        assert.ok(meta.ru && meta.ky && ['model', 'hypothesis', 'based'].includes(meta.truth), meta.id);
        // The import map of the page versions the module: it must be listed there.
        assert.ok(template.includes("'sims/" + meta.id + "'"), meta.id + ' in the import map');
        const mod = await load('sims/' + meta.id + '.js');
        assert.ok(Array.isArray(mod.stages) && mod.stages.length >= 4, meta.id + ' stages');
        mod.stages.forEach((st, i) => {
            assert.ok(st.ru && st.ky && st.ru !== st.ky, meta.id + ' stage ' + i);
            assert.ok(st.ru.length <= 220 && st.ky.length <= 240, meta.id + ' stage ' + i + ' is short');
        });
        if (mod.note) assert.ok(mod.note.ru && mod.note.ky, meta.id + ' note');
        const Sim = mod.default;
        assert.strictEqual(typeof Sim, 'function', meta.id);
        ['build', 'update', 'clock', 'stage'].forEach((m) => assert.strictEqual(typeof Sim.prototype[m], 'function',
                                                                              meta.id + '.' + m));
    }
});

test('the shaders of the scenarios keep away from what iPhones draw as NaN', () => {
    const files = ['theatre.js'].concat(fs.readdirSync(path.join(dir, 'sims')).map((f) => 'sims/' + f));
    for (const f of files) {
        const text = fs.readFileSync(path.join(dir, f), 'utf8');
        // Only the GLSL inside template strings.
        const glsl = (text.match(/`[^`]*`/g) || []).join('\n');
        assert.ok(!/[^_\w]atan\s*\(\s*[^)]*,/.test(glsl.replace(/cz_atan/g, '')), f + ': atan(y, x) only via cz_atan');
        assert.ok(!/pow\s*\(\s*-/.test(glsl), f + ': pow of a negative literal');
        if (/ShaderMaterial/.test(text) && /gl_FragColor/.test(glsl)) {
            assert.ok(/logdepthbuf_fragment/.test(glsl), f + ': logarithmic depth in the fragment shaders');
        }
    }
});
