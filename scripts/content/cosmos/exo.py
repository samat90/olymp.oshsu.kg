"""Exoplanet hosts within 100 light-years (Open Exoplanet Catalogue)."""
import gzip
import json
import math
import xml.etree.ElementTree as ET

import numpy as np

import stars
from sources import DATA, OEC, dump_json, fetch, rnd

R_JUP_IN_EARTH = 11.209
M_JUP_IN_EARTH = 317.83


def num(node, tag):
    child = node.find(tag)
    if child is None or child.text is None or not child.text.strip():
        return None
    try:
        return float(child.text)
    except ValueError:
        return None


def radius_from_mass(m_earth):
    """Typical radius for a planet of this mass (Earth units), used when no transit radius is known."""
    if m_earth < 2.0:
        return m_earth ** 0.28
    if m_earth < 130.0:
        return 0.81 * m_earth ** 0.59
    return min(13.0, 11.2)


def parse_angle(text, hours):
    parts = text.replace('+', '').split()
    sign = -1.0 if parts[0].startswith('-') else 1.0
    value = abs(float(parts[0])) + float(parts[1]) / 60.0 + (float(parts[2]) if len(parts) > 2 else 0) / 3600.0
    return sign * value * (15.0 if hours else 1.0)


def nearest_star(rows, vectors, ra_deg, dec_deg, dist_pc):
    """Index of the catalogue star at this position (within 20 arcsec and 15 % in distance), else -1."""
    v = stars.unit(np.array([ra_deg]), np.array([dec_deg]))[0]
    cos = vectors @ v
    for k in np.argsort(-cos)[:3]:
        sep = math.degrees(math.acos(min(1.0, float(cos[k]))))
        if sep < 20.0 / 3600.0 and abs(rows[k]['_dist'] - dist_pc) < 0.15 * dist_pc:
            return int(k)
    return -1


def build(rows):
    path = fetch(OEC, 'oec/systems.xml.gz')
    root = ET.fromstring(gzip.decompress(path.read_bytes()))
    by_hip = stars.hip_index(rows)
    by_gl = {}
    for i, r in enumerate(rows):
        num_gl = r['gl'].strip()
        if num_gl:
            by_gl[num_gl.replace('Gl ', 'GJ ').replace(' ', '')] = i
    near = json.loads((DATA / 'near.json').read_text('utf-8'))
    near_by_i = {s['i']: s for s in near}
    vectors = stars.unit(np.array([float(r['ra']) * 15.0 for r in rows]), np.array([float(r['dec']) for r in rows]))
    hosts = []
    for system in root.iter('system'):
        dist_pc = num(system, 'distance')
        if dist_pc is None or dist_pc * stars.LY_PER_PC > stars.NEAR_LY:
            continue
        ra_text = system.findtext('rightascension')
        dec_text = system.findtext('declination')
        for star in system.iter('star'):
            planets = []
            for planet in star.findall('planet'):
                lists = [x.text for x in planet.findall('list')]
                if 'Confirmed planets' not in lists:
                    continue
                period = num(planet, 'period')
                a = num(planet, 'semimajoraxis')
                radius = num(planet, 'radius')
                mass = num(planet, 'mass')
                m_star = num(star, 'mass') or 1.0
                if a is None and period is not None:
                    a = (m_star * (period / 365.25) ** 2) ** (1.0 / 3.0)
                if period is None and a is not None:
                    period = 365.25 * math.sqrt(a ** 3 / m_star)
                if radius is not None:
                    r_earth = radius * R_JUP_IN_EARTH
                elif mass is not None:
                    r_earth = radius_from_mass(mass * M_JUP_IN_EARTH)
                else:
                    r_earth = None
                if period is None or r_earth is None:
                    continue
                planets.append({'name': planet.findtext('name'), 'period': rnd(period, 4),
                                'r': rnd(r_earth, 2), 'a': rnd(a, 4)})
            if not planets:
                continue
            star_names = [n.text for n in star.findall('name')]
            idx = -1
            for name in star_names:
                if name.startswith('HIP ') and name[4:].isdigit() and int(name[4:]) in by_hip:
                    idx = by_hip[int(name[4:])]
                    break
                key = name.replace(' ', '')
                if key.startswith('GJ') and key in by_gl:
                    idx = by_gl[key]
                    break
            if idx < 0 and ra_text and dec_text:
                idx = nearest_star(rows, vectors, parse_angle(ra_text, True), parse_angle(dec_text, False), dist_pc)
            entry = {'star': star_names[0]}
            if idx >= 0:
                x, y, z = stars.star_position_ly(rows[idx])
                if idx in near_by_i:
                    entry = {'star': near_by_i[idx]['en'], 'ru': near_by_i[idx]['ru'], 'ky': near_by_i[idx]['ky']}
            elif ra_text and dec_text:
                ra = math.radians(parse_angle(ra_text, True))
                dec = math.radians(parse_angle(dec_text, False))
                d = dist_pc * stars.LY_PER_PC
                x, y, z = d * math.cos(dec) * math.cos(ra), d * math.cos(dec) * math.sin(ra), d * math.sin(dec)
            else:
                continue
            planets.sort(key=lambda p: p['a'])
            entry.update({'i': idx, 'x': rnd(x, 3), 'y': rnd(y, 3), 'z': rnd(z, 3), 'planets': planets})
            hosts.append(entry)
    hosts.sort(key=lambda h: (h['x'] ** 2 + h['y'] ** 2 + h['z'] ** 2, h['star']))
    print('exoplanet hosts', len(hosts), 'planets', sum(len(h['planets']) for h in hosts),
          'matched', sum(1 for h in hosts if h['i'] >= 0))
    return {'exoplanets.json': dump_json('exoplanets.json', hosts)}
