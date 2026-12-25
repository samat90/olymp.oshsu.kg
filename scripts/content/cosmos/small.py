"""Small bodies: JPL Small-Body Database elements (as shipped by wakusei-planets) plus a model main belt."""
import json
import math
import re
import struct

import numpy as np

from sources import DATA, WAKUSEI_TGZ, dump_json, npm_member, rnd

EPOCH = 2461200.5          # 2026-06-09 TT, the epoch of the belt rows
J2000 = 2451545.0
GAUSS_DEG = 0.9856076686   # mean motion of a 1 au orbit, degrees per day
MODEL_MAIN = 4000          # model main-belt bodies added after the catalogue rows
SEED = 20261224

GROUPS = ['main', 'hilda', 'trojan', 'centaur', 'classical', 'resonant', 'scattered']

# Kirkwood gaps (centre au, half width au): 4:1, 3:1, 5:2, 7:3, 2:1
GAPS = [(2.065, 0.02), (2.502, 0.015), (2.825, 0.015), (2.958, 0.01), (3.279, 0.03)]

NAMED = [
    # en, ru, ky, kind, source key, radius km
    ('Ceres', 'Церера', None, 'dwarf', 'dwarf:ceres', 469.7),
    ('Vesta', 'Веста', None, 'asteroid', 'minor:vesta', 262.7),
    ('Pallas', 'Паллада', None, 'asteroid', 'minor:pallas', 256.0),
    ('Hygiea', 'Гигея', None, 'asteroid', 'asteroid:hygiea', 216.5),
    ('Pluto', 'Плутон', None, 'dwarf', 'pluto', 1188.3),
    ('Eris', 'Эрида', None, 'dwarf', 'dwarf:eris', 1163.0),
    ('Haumea', 'Хаумеа', None, 'dwarf', 'dwarf:haumea', 798.0),
    ('Makemake', 'Макемаке', None, 'dwarf', 'dwarf:makemake', 715.0),
    ('Sedna', 'Седна', None, 'dwarf', 'dwarf:sedna', 500.0),
    ('Halley', 'Комета Галлея', 'Галлей кометасы', 'comet', 'comet:halley', 5.5),
    ('Encke', 'Комета Энке', 'Энке кометасы', 'comet', 'comet:encke', 2.4),
    ('Churyumov-Gerasimenko', 'Комета Чурюмова — Герасименко', 'Чурюмов — Герасименко кометасы', 'comet',
     'comet:churyumov-gerasimenko', 2.0),
    ('Hale-Bopp', 'Комета Хейла — Боппа', 'Хейл — Бопп кометасы', 'comet', 'comet:hale-bopp', 30.0),
    ('Tempel 1', 'Комета Темпеля 1', 'Темпель 1 кометасы', 'comet', 'comet:tempel-1', 3.0),
]
SKIP_ROWS = {'10 Hygiea'}

# JPL "Keplerian Elements for Approximate Positions of the Major Planets", Pluto, J2000 values and rates per century:
# a, e, i, L, long. perihelion, long. node.
PLUTO = [(39.48211675, -0.00031596), (0.2488273, 0.0000517), (17.14001206, 0.00004818),
         (238.92903833, 145.20780515), (224.06891629, -0.04062942), (110.30393684, -0.01183482)]


def js_text(member):
    return npm_member(WAKUSEI_TGZ, 'wakusei', 'dist/' + member).decode('utf-8')


def belt_rows():
    text = js_text('belts/data.js')
    groups = {}
    for match in re.finditer(r'"(\w+)": "([^"]*)"', text):
        rows = []
        for line in match.group(2).split('\\n'):
            parts = line.split('|')
            if parts[0] in SKIP_ROWS:
                continue
            rows.append([float(p) for p in parts[1:8]])
        groups[match.group(1)] = rows
    return groups


def object_fields(text, key):
    match = re.search(r'\b' + key + r': \{([^}]*)\}', text)
    fields = {}
    for name, value in re.findall(r'(\w+): (-?[\d.e+-]+)', match.group(1)):
        fields[name] = float(value)
    return fields


def ms_to_jd(ms):
    return ms / 86400000.0 + 2440587.5


def propagate(elements, epoch_jd):
    """Carry the mean anomaly from epoch_jd to EPOCH with the two-body mean motion."""
    n = GAUSS_DEG / elements['a'] ** 1.5
    elements['M'] = (elements['M'] + n * (EPOCH - epoch_jd)) % 360.0
    return elements


def named_elements():
    dwarf = js_text('data/dwarf.js')
    epoch_ms = float(re.search(r'const epoch = (\d+);', dwarf).group(1))
    minor = js_text('data/minor.js')
    comets = {}
    for line in js_text('data/comets.js').splitlines():
        line = line.strip().rstrip(',')
        if line.startswith('{ "id"'):
            item = json.loads(line)
            comets[item['id']] = item
    asteroids = {}
    for line in js_text('data/asteroids.js').splitlines():
        line = line.strip().rstrip(',')
        if line.startswith('{ "id"'):
            item = json.loads(line)
            asteroids[item['id']] = item
    out = []
    for en, ru, ky, kind, key, radius in NAMED:
        src, _, ident = key.partition(':')
        if src == 'dwarf':
            f = object_fields(dwarf, ident)
            el = propagate({'a': f['a'], 'e': f['e'], 'i': f['i'], 'node': f['node'], 'peri': f['w'],
                            'M': f['m']}, ms_to_jd(epoch_ms))
        elif src == 'minor':
            f = object_fields(minor, ident)
            el = propagate({'a': f['a'], 'e': f['e'], 'i': f['i'], 'node': f['node'], 'peri': f['w'],
                            'M': f['m']}, ms_to_jd(f['epoch']))
        elif src == 'asteroid':
            f = asteroids[ident]['elements']
            el = propagate({'a': f['a'], 'e': f['e'], 'i': f['i'], 'node': f['node'], 'peri': f['peri'],
                            'M': f['ma']}, f['epochJd'])
        elif src == 'comet':
            c = comets[ident]
            n = GAUSS_DEG / c['a'] ** 1.5
            el = {'a': c['a'], 'e': c['e'], 'i': c['i'], 'node': c['node'], 'peri': c['w'],
                  'M': (n * (EPOCH - c['tp'])) % 360.0}
        else:
            t = (EPOCH - J2000) / 36525.0
            a, e, i, lon, varpi, node = [v0 + rate * t for v0, rate in PLUTO]
            el = {'a': a, 'e': e, 'i': i, 'node': node % 360.0, 'peri': (varpi - node) % 360.0,
                  'M': (lon - varpi) % 360.0}
        item = {'en': en, 'ru': ru, 'ky': ky or ru, 'kind': kind}
        item.update({'a': rnd(el['a'], 6), 'e': rnd(el['e'], 6), 'i': rnd(el['i'], 4),
                     'node': rnd(el['node'], 4), 'peri': rnd(el['peri'], 4), 'M': rnd(el['M'], 4),
                     'epoch': EPOCH, 'r': radius})
        out.append(item)
    return out


def in_gap(a):
    return any(abs(a - centre) < half for centre, half in GAPS)


def model_main_belt(main_rows):
    """Faint main-belt bodies resampled from the catalogue orbits (keeps families and Kirkwood gaps)."""
    rng = np.random.default_rng(SEED)
    base = np.array(main_rows)
    out = []
    while len(out) < MODEL_MAIN:
        row = base[rng.integers(len(base))]
        a = row[0] + rng.normal(0.0, 0.015)
        if a < 2.1 or a > 3.3 or in_gap(a):
            continue
        e = float(np.clip(row[1] + rng.normal(0.0, 0.015), 0.0, 0.35))
        inc = abs(row[2] + rng.normal(0.0, 0.8))
        node = (row[3] + rng.normal(0.0, 25.0)) % 360.0
        peri = rng.uniform(0.0, 360.0)
        mean = rng.uniform(0.0, 360.0)
        # absolute magnitude: cumulative counts grow about 10^(0.4 H) for H 13..16.5
        u = rng.uniform()
        h = math.log10(10 ** (0.4 * 13.0) + u * (10 ** (0.4 * 16.5) - 10 ** (0.4 * 13.0))) / 0.4
        out.append([a, e, inc, node, peri, mean, h])
    return out


def build():
    groups = belt_rows()
    blob = bytearray()
    layout = []
    start = 0
    for name in GROUPS:
        rows = groups[name]
        for row in rows:
            blob += struct.pack('<7f', *row)
        layout.append({'name': name, 'start': start, 'n': len(rows)})
        start += len(rows)
    real = start
    model = model_main_belt(groups['main'])
    for row in model:
        blob += struct.pack('<7f', *row)
    layout.append({'name': 'main', 'start': start, 'n': len(model), 'model': True})
    count = start + len(model)
    (DATA / 'small.bin').write_bytes(bytes(blob))
    named = named_elements()
    meta = {'epoch': EPOCH, 'n': count, 'real': real, 'groups': layout, 'named': named}
    print('small bodies', count, 'catalogue', real, 'model', len(model))
    return {'small.bin': len(blob), 'small.json': dump_json('small.json', meta)}
