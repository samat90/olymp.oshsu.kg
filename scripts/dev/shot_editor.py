"""Screenshots of the solve page (/problem/<code>/submit) and the compiler in each phone tab: OUTDIR [BASE]."""
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
base = sys.argv[2] if len(sys.argv) > 2 else 'http://127.0.0.1:8000'
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w, h in ((375, 812), (768, 1024)):
        c = b.new_context(viewport={'width': w, 'height': h}, is_mobile=True, has_touch=True, device_scale_factor=1)
        p = c.new_page()
        p.goto(base + '/accounts/login/')
        p.fill('input[name=username]', 'devadmin'); p.fill('input[name=password]', os.environ['OLYMP_DEV_ADMIN_PASSWORD'])
        p.press('input[name=password]', 'Enter'); p.wait_for_load_state('networkidle')
        p.goto(base + '/problem/000009/submit'); p.wait_for_timeout(2500)
        for pane in ('statement', 'code', 'result'):
            p.click('.oe-mtab[data-pane=%s]' % pane); p.wait_for_timeout(600)
            p.screenshot(path=str(out / ('solve-%s-%d.png' % (pane, w))))
        p.goto(base + '/compiler/'); p.wait_for_timeout(3000)
        p.screenshot(path=str(out / ('compiler-%d.png' % w)))
        print(w, p.evaluate('document.documentElement.scrollWidth'))
        c.close()
    b.close()
