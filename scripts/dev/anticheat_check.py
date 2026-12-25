"""End-to-end check of the soft contest watcher on the local stand (WSL), at PC, tablet and phone sizes:
    /opt/pw/bin/python scripts/dev/anticheat_check.py
Logs in as devstudent, who must take part in the running contest "devtest" (move its end time forward
if it has ended). Expects: no windows and no disqualification; being away under 30 s is not reported;
30 s or more in the site's own Compiler tab is not reported; 30 s or more elsewhere is reported once;
a pasted piece of code stays in the editor and is only noted. The away time is played with a shifted
Date.now, so the check does not really wait 30 s."""
import os
import json
import sys

from playwright.sync_api import sync_playwright

SITE = 'http://127.0.0.1:8000'
SIZES = {'pc': (1440, 900), 'tablet': (768, 1024), 'phone': (390, 844)}
PASTE = 'int main() { long long secret_value_from_elsewhere = 1234567890123; return 0; }\n'

FAKE_CLOCK = """() => {
    if (window.__off !== undefined) return;
    window.__off = 0;
    const real = Date.now.bind(Date);
    Date.now = () => real() + window.__off;
}"""


def set_hidden(page, hidden):
    page.evaluate("""h => {
        Object.defineProperty(document, 'visibilityState', {value: h ? 'hidden' : 'visible', configurable: true});
        Object.defineProperty(document, 'hidden', {value: h, configurable: true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""", hidden)


def away(page, seconds, compiler_tab):
    page.evaluate(FAKE_CLOCK)
    if compiler_tab:
        # Another tab of the site (the Compiler) is in front and keeps its heartbeat.
        page.evaluate("""() => { window.__hb = setInterval(() => localStorage.setItem('olymp-active-tab',
            JSON.stringify({id: 'compiler-tab', t: Date.now()})), 1000);
            localStorage.setItem('olymp-active-tab', JSON.stringify({id: 'compiler-tab', t: Date.now()})); }""")
    set_hidden(page, True)
    page.wait_for_timeout(1500)
    page.evaluate('s => { window.__off += s * 1000; }', seconds)
    page.wait_for_timeout(2500)
    if compiler_tab:
        page.evaluate('() => clearInterval(window.__hb)')
    set_hidden(page, False)
    page.wait_for_timeout(1500)


def run(p, name, size):
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]},
                              permissions=['clipboard-read', 'clipboard-write'])
    page = ctx.new_page()
    dialogs = []
    page.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
    reports = []
    page.on('request', lambda r: reports.append(json.loads(r.post_data or '{}'))
            if r.method == 'POST' and 'anticheat' in r.url else None)
    ok = True

    def check(label, cond):
        nonlocal ok
        ok &= bool(cond)
        print('  %-55s %s' % (label, 'OK' if cond else 'FAIL'))

    page.goto(SITE + '/accounts/login/?next=/contest/devtest/')
    page.fill('input[name=username]', 'devstudent')
    page.fill('input[name=password]', os.environ['OLYMP_DEV_STUDENT_PASSWORD'])
    page.press('input[name=password]', 'Enter')
    page.wait_for_load_state('networkidle')

    page.goto(SITE + '/')
    tile = page.query_selector('a.tile-compiler')
    check('home: Compiler tile target=_blank', tile and tile.get_attribute('target') == '_blank')
    nav = page.query_selector('#nav-list a[href^="/compiler"]') or page.query_selector('nav a[href^="/compiler"]')
    check('menu: Compiler link target=_blank', nav and nav.get_attribute('target') == '_blank')

    page.goto(SITE + '/problem/000001')
    page.wait_for_load_state('networkidle')
    solve = page.query_selector('a.solve-button')
    check('problem: "solve in editor" stays in the same tab', solve and not solve.get_attribute('target'))
    check('tracking on during the contest', page.evaluate('!!window.OLYMP_ANTICHEAT'))

    reports.clear()
    away(page, 10, False)
    check('away 10 s: nothing reported', not reports)
    away(page, 31, True)
    check('away 31 s in our Compiler tab: nothing reported', not reports)
    away(page, 31, False)
    check('away 31 s elsewhere: one event reported', len(reports) == 1 and reports[0].get('kind') == 'hidden')

    page.goto(SITE + '/problem/000001/submit')
    page.wait_for_load_state('networkidle')
    page.wait_for_function('window.monaco && monaco.editor.getEditors().length > 0', timeout=20000)
    # Phones and tablets show the editor in its own tab.
    code_tab = page.query_selector('.oe-mtab:has-text("Код")')
    if code_tab and code_tab.is_visible():
        code_tab.evaluate('b => b.click()')
        page.wait_for_timeout(500)
    reports.clear()
    page.evaluate('t => navigator.clipboard.writeText(t)', PASTE)
    page.evaluate('() => { const e = monaco.editor.getEditors()[0]; e.setValue(""); e.focus(); }')
    page.keyboard.press('Control+V')
    page.wait_for_timeout(1500)
    value = page.evaluate('monaco.editor.getEditors()[0].getValue()')
    check('paste: code stays in the editor', 'secret_value_from_elsewhere' in value)
    check('paste: noted as a paste event', any(r.get('kind') == 'paste' for r in reports))
    check('no modal windows', not page.query_selector('.ac-modal'))
    check('no browser dialogs', not dialogs)
    browser.close()
    return ok


def main():
    ok = True
    with sync_playwright() as p:
        for name, size in SIZES.items():
            print(name, size)
            ok &= run(p, name, size)
    print('ALL OK' if ok else 'SOME FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
