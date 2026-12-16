/* Tests of times and dates in Kyrgyz (resources/common.js): «2 күн мурун» and Kyrgyz month names show
 * also in a browser that has no Kyrgyz dates of its own, instead of English.
 *
 *     node scripts/dev/test_date_locale.js
 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const vm = require('vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', '..', 'resources', 'common.js'), 'utf8');
const CODE = SOURCE.slice(SOURCE.indexOf('// Some browsers have no Kyrgyz'), SOURCE.indexOf('function register_time'));

function load(withKyrgyz) {
    const only = (real) => (list) => real(list).filter((code) => withKyrgyz || code !== 'ky');
    const intl = Object.create(Intl);
    intl.RelativeTimeFormat = class extends Intl.RelativeTimeFormat {
        constructor(code) { super(withKyrgyz || code !== 'ky' ? code : 'en'); }
        static supportedLocalesOf(list) { return only(Intl.RelativeTimeFormat.supportedLocalesOf)(list); }
    };
    intl.DateTimeFormat = {supportedLocalesOf: only(Intl.DateTimeFormat.supportedLocalesOf)};
    const context = {window: {}, Intl: intl, Math: Math};
    vm.createContext(context);
    vm.runInContext(CODE + '; window.date_locale = date_locale;', context);
    return context;
}

const DAY = 864e5, HOUR = 36e5, MINUTE = 6e4;

for (const withKyrgyz of [true, false]) {
    const kind = withKyrgyz ? 'with' : 'without';

    test(`relative times are Kyrgyz in a browser ${kind} Kyrgyz dates`, () => {
        const page = load(withKyrgyz);
        vm.runInContext('set_date_locale("ky")', page);
        const format = page.window.format_ms;
        assert.strictEqual(format(-2 * DAY), '2 күн мурун');
        assert.strictEqual(format(-3 * HOUR), '3 саат мурун');
        assert.strictEqual(format(-30e3), '30 секунд мурун');
        assert.strictEqual(format(5 * MINUTE), '5 мүнөттөн кийин');
        assert.strictEqual(format(2 * DAY), '2 күндөн кийин');
        assert.strictEqual(format(-200 * DAY), '');
    });

    test(`month names are never English in Kyrgyz, ${kind} Kyrgyz dates`, () => {
        const code = load(withKyrgyz).window.date_locale('ky');
        const month = new Date(2026, 0, 5).toLocaleDateString(code, {month: 'short'});
        assert.match(month, /^[Яя]нв/);
    });
}

test('other languages stay as they are', () => {
    const page = load(false);
    assert.strictEqual(page.window.date_locale('en'), 'en');
    assert.strictEqual(page.window.date_locale('ru'), 'ru');
    vm.runInContext('set_date_locale("ru")', page);
    assert.strictEqual(page.window.format_ms(-2 * DAY), '2 дня назад');
});
