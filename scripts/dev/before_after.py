"""Before/after screenshots for the report. Old assets are in adaptive-shots/old (git show HEAD:...)."""
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8000'
ROOT = Path('adaptive-shots')
OLD = {'modern.css': 'modern.css', 'olymp-editor.css': 'olymp-editor.css', 'solve.js': 'solve.js', 'common.js': 'common.js',
       'typing.css': 'typing.css', 'oshsu-admin.css': 'oshsu-admin.css'}
SHOTS = [('solve', '/problem/000009/submit', 'code', 3000), ('contests', '/contests/', None, 1500), ('users', '/users/', None, 1100),
         ('typing', '/typing/', None, 2400), ('contest', '/contest/primer2026', None, 1500), ('status', '/status/', None, 900)]


def route_old(route):
    name = route.request.url.split('?')[0].rsplit('/', 1)[-1]
    if name in OLD:
        route.fulfill(body=(ROOT / 'old' / OLD[name]).read_bytes(), content_type='text/css' if name.endswith('css') else 'application/javascript')
    else:
        route.continue_()


def main():
    out = ROOT / 'final'; out.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for mode in ('before', 'after'):
            ctx = b.new_context(viewport={'width': 375, 'height': 812}, is_mobile=True, has_touch=True, device_scale_factor=1)
            ctx.add_init_script("try{localStorage.setItem('oshsu-theme','light')}catch(e){}")
            p = ctx.new_page()
            p.goto(BASE + '/accounts/login/'); p.fill('input[name=username]', 'devadmin'); p.fill('input[name=password]', os.environ['OLYMP_DEV_ADMIN_PASSWORD'])
            p.press('input[name=password]', 'Enter'); p.wait_for_load_state('networkidle')
            if mode == 'before':
                ctx.route('**/*', route_old)
                p.add_init_script("document.addEventListener('DOMContentLoaded',()=>{var s=document.createElement('style');s.textContent='.oe-mtabs{display:none!important}';document.head.appendChild(s)})")
            for name, url, tab, cap in SHOTS:
                p.goto(BASE + url); p.wait_for_timeout(2500)
                if mode == 'after' and tab:
                    p.click('.oe-mtab[data-pane=%s]' % tab); p.wait_for_timeout(500)
                full = min(p.evaluate('document.documentElement.scrollHeight'), cap)
                if name != 'solve':
                    p.set_viewport_size({'width': 375, 'height': max(812, full)}); p.wait_for_timeout(300)
                p.screenshot(path=str(out / ('%s-%s.jpg' % (name, mode))), type='jpeg', quality=60)
                p.set_viewport_size({'width': 375, 'height': 812})
            if mode == 'after':
                p.goto(BASE + '/problem/000009/submit'); p.wait_for_timeout(2000)
                for pane in ('statement', 'result'):
                    p.click('.oe-mtab[data-pane=%s]' % pane); p.wait_for_timeout(500)
                    p.screenshot(path=str(out / ('solve-%s-after.jpg' % pane)), type='jpeg', quality=60)
                p.goto(BASE + '/compiler/'); p.wait_for_timeout(3000)
                p.screenshot(path=str(out / 'compiler-after.jpg'), type='jpeg', quality=60)
            ctx.close()
        b.close()


main()
