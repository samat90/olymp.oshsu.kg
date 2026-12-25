"""Stars (HYG v4.1) and constellation figures (d3-celestial)."""
import csv
import json
import math
import re
import struct

import numpy as np

import names
from sources import D3C, HYG_CSV, dump_json, fetch, rnd, DATA

LY_PER_PC = 3.261563777
NEAR_LY = 100.0
NEAR_PC = NEAR_LY / LY_PER_PC

# B-V at the start of each spectral class (subclass 0) and the next one, for stars without a measured colour.
CLASS_BV = [('O', -0.33, -0.30), ('B', -0.30, 0.00), ('A', 0.00, 0.30), ('F', 0.30, 0.58),
            ('G', 0.58, 0.81), ('K', 0.81, 1.40), ('M', 1.40, 2.00), ('L', 2.0, 2.2), ('T', 2.2, 2.3)]


def ballesteros(bv):
    """Effective temperature from B-V (Ballesteros 2012)."""
    return 4600.0 * (1.0 / (0.92 * bv + 1.7) + 1.0 / (0.92 * bv + 0.62))


def bv_from_spect(spect):
    s = (spect or '').strip()
    if s.startswith(('D', 'WD')):
        return 0.0
    match = re.match(r'(?:sd|d|g|c)?([OBAFGKMLT])(\d(?:\.\d)?)?', s)
    if not match:
        return 0.65
    for cls, lo, hi in CLASS_BV:
        if cls == match.group(1):
            sub = float(match.group(2) or 5)
            return lo + (hi - lo) * sub / 10.0
    return 0.65


MS_ABS = [(5, -5.7), (10, -4.0), (15, -1.2), (20, 0.6), (25, 1.9), (30, 2.7), (35, 3.5), (40, 4.4),
          (45, 5.1), (50, 5.9), (55, 7.4), (60, 8.8), (65, 12.3), (69, 16.0)]
GIANT_ABS = [(5, -6.0), (10, -5.0), (15, -2.2), (20, 0.0), (30, 0.6), (40, 0.6), (45, 0.3), (50, 0.7),
             (55, -0.2), (60, -0.4), (65, -0.8), (69, -1.0)]
LUM_ABS = {'Ia': -7.0, 'Iab': -6.0, 'Ib': -5.0, 'I': -6.0, 'II': -2.5}


def interp(table, x):
    xs = [p[0] for p in table]
    ys = [p[1] for p in table]
    return float(np.interp(x, xs, ys))


def spectroscopic_absmag(spect):
    """Rough absolute magnitude from the spectral and luminosity class, for stars without a parallax."""
    s = (spect or '').strip()
    match = re.match(r'(?:sd|d|g|c)?([OBAFGKM])(\d(?:\.\d)?)?\s*(Iab|Ia|Ib|III|II|IV|V|I)?', s)
    if not match:
        return 0.0
    x = 'OBAFGKM'.index(match.group(1)) * 10 + float(match.group(2) or 5)
    lum = match.group(3) or ('III' if match.group(1) in 'KM' else 'V')
    if lum in LUM_ABS:
        return LUM_ABS[lum]
    if lum == 'III':
        return interp(GIANT_ABS, x)
    if lum == 'IV':
        return (interp(GIANT_ABS, x) + interp(MS_ABS, x)) / 2.0
    return interp(MS_ABS, x)


def place_without_parallax(r):
    """Distance from the spectroscopic absolute magnitude; position along the catalogue direction."""
    absmag = spectroscopic_absmag(r['spect'])
    dist = min(3000.0, max(10.0, 10.0 ** ((float(r['mag']) - absmag + 5.0) / 5.0)))
    ra = math.radians(float(r['ra']) * 15.0)
    dec = math.radians(float(r['dec']))
    r['x'] = repr(dist * math.cos(dec) * math.cos(ra))
    r['y'] = repr(dist * math.cos(dec) * math.sin(ra))
    r['z'] = repr(dist * math.sin(dec))
    r['vx'] = r['vy'] = r['vz'] = '0'
    r['absmag'] = repr(float(r['mag']) - 5.0 * math.log10(dist / 10.0))
    return dist


def load_rows():
    path = fetch(HYG_CSV, 'hygdata_v41.csv')
    with open(path, newline='', encoding='utf-8') as handle:
        rows = list(csv.DictReader(handle))
    out = []
    for r in rows:
        if r['id'] == '0':
            continue
        dist = float(r['dist'])
        mag = float(r['mag'])
        if dist <= 0:
            continue
        if dist >= 100000:
            if mag > 7.5:
                continue
            dist = place_without_parallax(r)
            r['_est'] = True
        if mag > 7.5 and dist > NEAR_PC:
            continue
        r['_dist'] = dist
        r['_mag'] = mag
        r['_ci'] = float(r['ci']) if r['ci'].strip() else bv_from_spect(r['spect'])
        out.append(r)
    out.sort(key=lambda r: (r['_mag'], int(r['id'])))
    return out


def d3_tables():
    consts = json.loads(fetch(D3C + 'constellations.json', 'd3c/constellations.json').read_text('utf-8'))
    lines = json.loads(fetch(D3C + 'constellations.lines.json', 'd3c/constellations.lines.json').read_text('utf-8'))
    starnames = json.loads(fetch(D3C + 'starnames.json', 'd3c/starnames.json').read_text('utf-8'))
    return consts, lines, starnames


def star_names(r, latin_gen, d3ru, twins=()):
    """(en, ru, ky, b) for one HYG row."""
    hip = r['hip'].strip()
    gl = r['gl'].strip()
    con = r['con'].strip()
    g = names.greek(r['bayer'].strip())
    flam = r['flam'].strip()
    b = None
    if g and con:
        b = g[0] + ' ' + con
    elif flam and con:
        b = flam + ' ' + con
    for key in (hip, gl):
        if key and key in names.STAR_OVERRIDES:
            en, ru, ky = names.STAR_OVERRIDES[key]
            return en, ru, names.ky_of(ru, ky), b
    proper = r['proper'].strip()
    comp = ''
    match = re.search(r'\d([A-C])$', gl)
    if match:
        comp = ' ' + match.group(1)
    if proper:
        value = names.RU_PROPER.get(proper)
        suffix = comp if proper in twins else ''
        if isinstance(value, tuple):
            return proper + suffix, value[0] + suffix, value[1] + suffix, b
        base = re.match(r'^(.*) ([A-C])$', proper)
        found = None
        if base:
            found = names.RU_PROPER.get(base.group(1)) or d3ru.get(base.group(1))
            if isinstance(found, tuple):
                found = found[0]
        if value:
            ru = value
        elif found:
            ru = found + ' ' + base.group(2)
        else:
            ru = d3ru.get(hip) or names.translit(proper)
        letter = re.match(r'^.* ([A-C])$', proper)
        if letter and not ru.endswith(' ' + letter.group(1)):
            ru += ' ' + letter.group(1)
        return proper + suffix, ru + suffix, ru + suffix, b
    if con in names.CONSTELLATIONS and (g or flam):
        ru_gen = names.CONSTELLATIONS[con][1]
        lat = latin_gen.get(con, con)
        if g:
            en, ru = g[1] + ' ' + lat, g[2] + ' ' + ru_gen
        else:
            en, ru = flam + ' ' + lat, flam + ' ' + ru_gen
        return en + comp, ru + comp, ru + comp, b
    num = names.gliese_number(gl)
    if num:
        return 'Gliese ' + num, 'Глизе ' + num, 'Глизе ' + num, b
    for label, value in (('HIP', hip), ('HD', r['hd'].strip()), ('HR', r['hr'].strip())):
        if value:
            return label + ' ' + value, label + ' ' + value, label + ' ' + value, b
    return 'HYG ' + r['id'], 'HYG ' + r['id'], 'HYG ' + r['id'], b


def build_stars():
    rows = load_rows()
    consts, _, starnames = d3_tables()
    latin_gen = {f['id']: f['properties']['gen'] for f in consts['features']}
    d3ru = {}
    for hip, item in starnames.items():
        if item.get('name') and item.get('ru'):
            d3ru[hip] = item['ru']
            d3ru[item['name']] = item['ru']
    proper_count = {}
    for r in rows:
        if r['proper'].strip():
            proper_count[r['proper'].strip()] = proper_count.get(r['proper'].strip(), 0) + 1
    twins = {name for name, count in proper_count.items() if count > 1}
    blob = bytearray()
    idx_names = {}
    near = []
    for i, r in enumerate(rows):
        x, y, z = float(r['x']), float(r['y']), float(r['z'])
        vx, vy, vz = float(r['vx']), float(r['vy']), float(r['vz'])
        blob += struct.pack('<8f', x, y, z, float(r['absmag']), r['_ci'], vx, vy, vz)
        dist_ly = r['_dist'] * LY_PER_PC
        named = r['proper'].strip() or r['_mag'] <= 3.5 or dist_ly <= 20.0
        if not named and (dist_ly > NEAR_LY or r.get('_est')):
            continue
        en, ru, ky, b = star_names(r, latin_gen, d3ru, twins)
        if named:
            entry = {'en': en, 'ru': ru, 'ky': ky}
            if b:
                entry['b'] = b
            if r['con'].strip():
                entry['con'] = r['con'].strip()
            if r['hip'].strip():
                entry['hip'] = int(r['hip'])
            idx_names[str(i)] = entry
        if dist_ly <= NEAR_LY and not r.get('_est'):
            near.append({
                'en': en, 'ru': ru, 'ky': ky,
                'x': rnd(x * LY_PER_PC, 3), 'y': rnd(y * LY_PER_PC, 3), 'z': rnd(z * LY_PER_PC, 3),
                'd': rnd(dist_ly, 3), 'mag': rnd(r['_mag'], 2), 'absmag': rnd(float(r['absmag']), 2),
                'ci': rnd(r['_ci'], 3), 'temp': int(round(ballesteros(r['_ci']), -1)),
                'spect': r['spect'].strip(), 'i': i,
            })
    near.sort(key=lambda s: (s['d'], s['i']))
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / 'stars.bin').write_bytes(bytes(blob))
    sizes = {'stars.bin': len(blob)}
    sizes['stars.idx.json'] = dump_json('stars.idx.json', {'n': len(rows), 'names': idx_names})
    sizes['near.json'] = dump_json('near.json', near)
    print('stars', len(rows), 'named', len(idx_names), 'near', len(near))
    return rows, sizes


def unit(ra_deg, dec_deg):
    ra = np.radians(ra_deg)
    dec = np.radians(dec_deg)
    return np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)], axis=-1)


def build_constellations(rows):
    consts, lines, _ = d3_tables()
    bright = [i for i, r in enumerate(rows) if r['_mag'] <= 6.6]
    vec = unit(np.array([float(rows[i]['ra']) * 15.0 for i in bright]),
               np.array([float(rows[i]['dec']) for i in bright]))
    mags = np.array([rows[i]['_mag'] for i in bright])
    by_id = {f['id']: f for f in lines['features']}
    out = []
    worst = []
    done = set()
    for feature in sorted(consts['features'], key=lambda f: f['id']):
        cid = feature['id']
        if cid in done:
            continue
        done.add(cid)
        ru, _, ky = names.CONSTELLATIONS[cid]
        pairs = []
        seen = set()
        cache = {}
        for strip in by_id[cid]['geometry']['coordinates']:
            prev = None
            for lon, lat in strip:
                key = (round(lon, 4), round(lat, 4))
                if key not in cache:
                    v = unit(np.array([lon % 360.0]), np.array([lat]))[0]
                    cos = vec @ v
                    # nearest by angle; among near-equal candidates the brighter one
                    ang = np.degrees(np.arccos(np.clip(cos, -1, 1)))
                    score = ang + np.where(ang < 0.05, mags * 0.001, 0)
                    k = int(np.argmin(score))
                    worst.append((float(ang[k]), cid, lon, lat))
                    cache[key] = bright[k]
                cur = cache[key]
                if prev is not None and prev != cur:
                    pair = (min(prev, cur), max(prev, cur))
                    if pair not in seen:
                        seen.add(pair)
                        pairs.append([prev, cur])
                prev = cur
        out.append({'id': cid, 'en': feature['properties']['name'], 'ru': ru, 'ky': names.ky_of(ru, ky),
                    'lines': pairs})
    worst.sort(reverse=True)
    print('constellations', len(out), 'worst matches', [(round(w[0], 2), w[1]) for w in worst[:5]])
    return {'constellations.json': dump_json('constellations.json', out)}


def hip_index(rows):
    return {int(r['hip']): i for i, r in enumerate(rows) if r['hip'].strip()}


def star_position_ly(r):
    return [float(r['x']) * LY_PER_PC, float(r['y']) * LY_PER_PC, float(r['z']) * LY_PER_PC]


def angular_sep(ra1, dec1, ra2, dec2):
    a = math.radians
    c = (math.sin(a(dec1)) * math.sin(a(dec2)) +
         math.cos(a(dec1)) * math.cos(a(dec2)) * math.cos(a(ra1 - ra2)))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))
