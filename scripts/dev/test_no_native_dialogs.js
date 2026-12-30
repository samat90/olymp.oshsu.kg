/* The site uses its own windows (resources/ui.js: OlympUI.confirm, OlympUI.ask, OlympUI.toast), never the
 * browser's prompt() and confirm(). alert() is shown by ui.js as the site's notice, so it may stay.
 * A `window.OlympUI ? OlympUI.confirm(...) : window.confirm(...)` fallback for pages without ui.js is allowed.
 *
 *     node scripts/dev/test_no_native_dialogs.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');

const ROOT = path.join(__dirname, '..', '..');
const SKIP_DIRS = new Set(['libs', 'node_modules', 'vendor']);
const CALL = /(^|[^\w.$])((?:window\.|root\.|self\.)?(prompt|confirm))\s*\(/g;

function files(dir, ext, out) {
    for (const name of fs.readdirSync(dir)) {
        const full = path.join(dir, name);
        const stat = fs.statSync(full);
        if (stat.isDirectory()) {
            if (!SKIP_DIRS.has(name)) files(full, ext, out);
        } else if (name.endsWith(ext) && !name.endsWith('.min.js')) {
            out.push(full);
        }
    }
    return out;
}

function offenders(text) {
    const found = [];
    const lines = text.split('\n');
    lines.forEach((line, i) => {
        const trimmed = line.trim();
        if (trimmed.startsWith('//') || trimmed.startsWith('*') || trimmed.startsWith('/*')) return;
        CALL.lastIndex = 0;
        let m;
        while ((m = CALL.exec(line))) {
            const before = lines.slice(Math.max(0, i - 2), i).join('\n') + '\n' + line.slice(0, m.index + m[1].length);
            if (/OlympUI\s*\?[^;]*$/.test(before)) continue;    // the fallback of a page without ui.js
            found.push((i + 1) + ': ' + trimmed);
        }
    });
    return found;
}

test('the scan finds the browser\'s dialogs and lets the site\'s own and their fallbacks pass', () => {
    assert.strictEqual(offenders("var x = prompt('Имя', '');").length, 1);
    assert.strictEqual(offenders("if (window.confirm('Удалить?')) go();").length, 1);
    assert.strictEqual(offenders('<a onclick="return confirm(1)">').length, 1);
    assert.strictEqual(offenders("OlympUI.confirm('Удалить?').then(go);").length, 0);
    assert.strictEqual(offenders("var ask = window.OlympUI ? window.OlympUI.confirm(t) : Promise.resolve(window.confirm(t));").length, 0);
    assert.strictEqual(offenders("var ask = window.OlympUI ? window.OlympUI.confirm(t)\n    : Promise.resolve(window.confirm(t));").length, 0);
    assert.strictEqual(offenders("showPrompt(x); reconfirm(y); alert('Ошибка');").length, 0);
});

test('no page of the site opens the browser\'s prompt() or confirm()', () => {
    const list = files(path.join(ROOT, 'resources'), '.js', []).concat(files(path.join(ROOT, 'templates'), '.html', []));
    const bad = [];
    list.forEach((file) => {
        if (file.endsWith(path.join('resources', 'ui.js'))) return;
        offenders(fs.readFileSync(file, 'utf8')).forEach((o) => bad.push(path.relative(ROOT, file) + ':' + o));
    });
    assert.deepStrictEqual(bad, []);
});
