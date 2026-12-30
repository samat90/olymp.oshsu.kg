"""Admin theme audit on the local stand: mixed light/dark surfaces, low contrast, overflow.

WSL: ADMIN_URL_PREFIX=<prefix> /opt/pw/bin/python scripts/dev/admin_audit.py OUTDIR THEME WIDTH [--shots]
"""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8000'
ADMIN = BASE + '/' + os.environ.get('ADMIN_URL_PREFIX', 'admin')

PROBE = r"""(theme) => {
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(',').map(parseFloat); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const lum = (c) => { const f = v => { v/=255; return v<=0.03928? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b); };
  const bgOf = (el) => { for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c.a > 0.5) return c; } return {r:255,g:255,b:255,a:1}; };
  const name = (el) => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') + (typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/).slice(0,2).join('.') : '');
  const mixed = [], low = [];
  const seen = new Set();
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    if (el.closest('#adminbar, #adminbarwrap, .wp-submenu, .wp-submenu-wrap')) continue;
    const c = parse(cs.backgroundColor);
    if (c && c.a > 0.5 && r.width * r.height > 2500) {
      const L = lum(c);
      if ((theme === 'light' && L < 0.12) || (theme === 'dark' && L > 0.55)) mixed.push(name(el) + ' ' + cs.backgroundColor + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
    }
    let own = ''; for (const n of el.childNodes) if (n.nodeType === 3) own += n.textContent;
    if (own.trim().length > 1) {
      const fg = parse(cs.color); const bg = bgOf(el);
      if (fg) { const a = lum(fg), b = lum(bg); const ratio = (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
        if (ratio < 3 && !seen.has(name(el))) { seen.add(name(el)); low.push(name(el) + ' ' + ratio.toFixed(1) + ' "' + own.trim().slice(0,18) + '"'); } }
    }
  }
  const vw = document.documentElement.clientWidth;
  const sw = document.documentElement.scrollWidth;
  return {mixed: mixed.slice(0, 8), nmixed: mixed.length, low: low.slice(0, 8), nlow: low.length, over: sw - vw};
}"""


def main():
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    theme, width = sys.argv[2], int(sys.argv[3])
    shots = '--shots' in sys.argv
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        ctx = b.new_context(viewport={'width': width, 'height': 900}, is_mobile=width < 700, has_touch=width < 700,
                            color_scheme=theme)
        ctx.add_init_script("try{localStorage.setItem('oshsu-theme','%s')}catch(e){}" % theme)
        p = ctx.new_page()
        p.goto(BASE + '/accounts/login/')
        p.fill('input[name=username]', 'devadmin'); p.fill('input[name=password]', os.environ['OLYMP_DEV_ADMIN_PASSWORD'])
        p.press('input[name=password]', 'Enter'); p.wait_for_load_state('networkidle')
        p.goto(ADMIN + '/')
        lists = sorted({a for a in p.eval_on_selector_all('a[href]', 'els => els.map(e => e.getAttribute("href"))')
                        if a and a.rstrip('/').count('/') == 3 and a.startswith('/' + ADMIN.rsplit('/', 1)[1] + '/') and 'jsi18n' not in a})
        urls = [ADMIN + '/']
        for l in lists:
            urls.append(BASE + l)
            urls.append(BASE + l + 'add/')
        extra = ['/judge/profile/1/change/', '/auth/user/1/change/', '/judge/problem/', '/judge/contest/1/change/']
        urls += [ADMIN + e for e in extra]
        urls += [ADMIN + '/generate-users/', ADMIN + '/import-problem/', ADMIN + '/integrations/', ADMIN + '/attendance/']
        report = []
        for url in dict.fromkeys(urls):
            try:
                resp = p.goto(url, wait_until='load', timeout=40000)
                p.wait_for_timeout(600)
                res = p.evaluate(PROBE, theme)
                res.update(url=url.replace(BASE, ''), status=resp.status if resp else 0)
                if shots:
                    full = min(p.evaluate('document.documentElement.scrollHeight'), 4000)
                    p.set_viewport_size({'width': width, 'height': max(900, full)})
                    p.screenshot(path=str(out / (url.replace(BASE, '').strip('/').replace('/', '_') + f'-{width}-{theme}.jpg')), type='jpeg', quality=55)
                    p.set_viewport_size({'width': width, 'height': 900})
            except Exception as e:  # noqa
                res = {'url': url.replace(BASE, ''), 'err': str(e)[:80]}
            report.append(res)
            print(res.get('status'), res['url'], 'mixed', res.get('nmixed'), res.get('mixed', [])[:2], 'low', res.get('nlow'), res.get('low', [])[:2], 'over', res.get('over'), res.get('err', ''), flush=True)
        (out / f'admin-{theme}-{width}.json').write_text(json.dumps(report, ensure_ascii=False, indent=1))
        b.close()


main()
