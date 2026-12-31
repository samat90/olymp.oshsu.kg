/* Editor settings kept by the browser (resources/editor/olymp-editor.js): the console follows the site theme
 * unless a colour was chosen, and an old saved default does not stick.
 *
 *     node scripts/dev/test_editor_settings.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'editor', 'olymp-editor.js'), 'utf8');
const KEY = 'olymp-editor-settings';

function page(saved, theme) {
    const store = {};
    if (saved !== undefined) store[KEY] = JSON.stringify(saved);
    const localStorage = {
        getItem: (k) => (k in store ? store[k] : null),
        setItem: (k, v) => { store[k] = String(v); },
    };
    const html = {getAttribute: () => theme};
    const document = {
        documentElement: html, addEventListener() {}, dispatchEvent() {}, getElementById: () => null,
        createElement: () => ({}), head: {appendChild() {}},
    };
    const window = {
        localStorage, document, matchMedia: () => ({matches: false, addEventListener() {}}),
        MutationObserver: function () { this.observe = () => {}; },
    };
    window.window = window;
    const context = vm.createContext(Object.assign(window, {
        CustomEvent: function () {}, sessionStorage: localStorage, URL, Promise, setTimeout,
    }));
    vm.runInContext(SOURCE, context);
    return {E: context.OlympEditor, store};
}

test('a console colour saved before version 2 as the old default «white» follows the site', () => {
    const {E} = page({theme: 'auto', fontSize: 16, terminal: 'light'}, 'dark');
    assert.strictEqual(E.terminalTheme().background, '#1e1e1e');
});

test('white chosen after version 2 stays white', () => {
    const {E} = page({v: 2, terminal: 'light'}, 'dark');
    assert.strictEqual(E.terminalTheme().background, '#ffffff');
});

test('other old colours stay as chosen', () => {
    const {E} = page({terminal: 'blue'}, 'dark');
    assert.strictEqual(E.terminalTheme().background, '#0f2a4a');
});

test('the console follows the site theme by default', () => {
    assert.strictEqual(page(undefined, 'dark').E.terminalTheme().background, '#1e1e1e');
    assert.strictEqual(page(undefined, 'light').E.terminalTheme().background, '#ffffff');
});
