"""Responsive audit of the local site: horizontal overflow, small tap targets, screenshots.

Run inside WSL:  /opt/pw/bin/python scripts/dev/responsive_audit.py OUTDIR [--theme dark] [--lang ky] [--only substr]
Needs the local stand on :8000 and the devadmin account (see scripts/dev/README.md).
Set ADMIN_URL_PREFIX to the admin path of the local settings to include the admin pages.
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8000'
ADMIN = '/' + os.environ.get('ADMIN_URL_PREFIX', 'admin')
PAGES = [
    '/', '/accounts/login/', '/accounts/register/', '/problems/', '/problem/000009',
    '/problem/000009/submit', '/compiler/', '/submissions/', '/submission/4382', '/users/', '/user/devadmin',
    '/contests/', '/contest/devtest', '/contest/devtest/ranking/', '/contest/primer2026', '/blog/', '/post/1-nedelya-nauki-2026-anons',
    '/tickets/', '/organizations/', '/about/', '/guide/', '/tos/', '/privacy/', '/typing/', '/typing/records/',
    '/quiz/', '/quiz/my/', '/quiz/join/', '/quiz/ortdemoq/', '/quiz/ortdemoq/edit/', '/quiz/new/',
    '/courses/', '/courses/my/', '/courses/ortdemo1/', '/courses/ortdemo1/learn/', '/courses/new/',
    '/daily/', '/achievements/', '/cards/', '/cards/my/', '/cards/algebra-f/', '/ort/', '/ort/bank/', '/ort/progress/',
    '/classes/', '/my-problems/', '/my-problems/new/', '/status/',
    '/accounts/password/reset/', '/accounts/password/change/', '/edit/profile/', '/user/devadmin/solved',
    ADMIN + '/', ADMIN + '/judge/problem/', ADMIN + '/attendance/', ADMIN + '/generate-users/', ADMIN + '/judge/contest/',
    ADMIN + '/judge/submission/', ADMIN + '/judge/profile/',
]
WIDTHS = [(375, 812), (768, 1024), (1280, 800)]

PROBE = r"""() => {
  const vw = document.documentElement.clientWidth;
  const sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
  const bad = [];
  const clipped = (el) => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const o = getComputedStyle(p).overflowX; if (o === 'auto' || o === 'scroll') return true; } return false; };
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed' || cs.visibility === 'hidden' || cs.display === 'none') continue;
    if (r.right > vw + 1 && !clipped(el)) bad.push(el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/s+/).slice(0, 2).join('.') : '') + ' r=' + Math.round(r.right));
  }
  let small = 0; const smallEx = [];
  for (const el of document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,[role=button]')) {
    const r = el.getBoundingClientRect(); if (r.width === 0 || r.height === 0) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden') continue;
    if (r.height < 36 || r.width < 36) { small++; if (smallEx.length < 4) smallEx.push((el.textContent || el.name || el.className || el.tagName).toString().trim().slice(0, 18) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height)); }
  }
  return {vw, sw, over: sw - vw, bad: bad.slice(0, 6), nbad: bad.length, small, smallEx};
}"""


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    args = sys.argv[2:]
    theme = args[args.index('--theme') + 1] if '--theme' in args else 'light'
    lang = args[args.index('--lang') + 1] if '--lang' in args else 'ru'
    only = args[args.index('--only') + 1] if '--only' in args else None
    width = int(args[args.index('--width') + 1]) if '--width' in args else None
    pages = [p for p in dict.fromkeys(PAGES) if not only or only in p]
    report = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for w, h in [x for x in WIDTHS if not width or x[0] == width]:
            ctx = browser.new_context(viewport={'width': w, 'height': h}, is_mobile=w < 700, has_touch=w < 700,
                                      device_scale_factor=1)
            ctx.add_init_script("try{localStorage.setItem('oshsu-theme','%s')}catch(e){}" % theme)
            ctx.add_cookies([{'name': 'django_language', 'value': lang, 'url': BASE}])
            page = ctx.new_page()
            page.goto(BASE + '/accounts/login/')
            page.fill('input[name=username]', 'devadmin')
            page.fill('input[name=password]', 'devadmin-local-2026')
            page.press('input[name=password]', 'Enter')
            page.wait_for_load_state('networkidle')
            for url in pages:
                try:
                    resp = page.goto(BASE + url, wait_until='load', timeout=30000)
                    page.wait_for_timeout(700)
                    res = page.evaluate(PROBE)
                    res.update(url=url, w=w, status=resp.status if resp else 0)
                    name = url.strip('/').replace('/', '_') or 'home'
                    full = min(page.evaluate('document.documentElement.scrollHeight'), 5000)
                    page.set_viewport_size({'width': w, 'height': max(h, full)})
                    page.wait_for_timeout(300)
                    page.screenshot(path=str(out / f'{name}-{w}-{theme}-{lang}.jpg'), type='jpeg', quality=55)
                    page.set_viewport_size({'width': w, 'height': h})
                except Exception as e:  # noqa
                    res = {'url': url, 'w': w, 'err': str(e)[:100]}
                report.append(res)
                flag = 'OVER' if res.get('over', 0) > 0 else 'ok  '
                print(flag, w, res.get('status'), url, res.get('over'), res.get('nbad'), res.get('bad', [])[:2], 'small', res.get('small'), flush=True)
            ctx.close()
        browser.close()
    (out / f'report-{theme}-{lang}-{width or 'all'}.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))


main()
