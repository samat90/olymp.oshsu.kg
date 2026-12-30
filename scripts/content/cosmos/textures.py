"""Equirectangular WebP textures: public-domain and CC BY maps, plus procedural maps where no free map exists."""
import io

import numpy as np
from PIL import Image, ImageFilter

from sources import (ASTRAEUS_TGZ, EARTHVIS_TGZ, TEX, WAKUSEI_RAW, fetch, npm_image)

W, H = 2048, 1024
QUALITY = 80


def save(name, img, quality=QUALITY, lossless=False):
    TEX.mkdir(parents=True, exist_ok=True)
    path = TEX / name
    buf = io.BytesIO()
    img.save(buf, 'WEBP', quality=quality, method=6, lossless=lossless)
    path.write_bytes(buf.getvalue())
    return path.stat().st_size


def resized(img, size=(W, H)):
    img = img.convert('RGBA' if img.mode == 'RGBA' else 'RGB')
    if img.size != size:
        img = img.resize(size, Image.LANCZOS)
    return img


def wakusei(name):
    path = fetch(WAKUSEI_RAW + name + '-2048.webp', 'wak/' + name + '-2048.webp')
    return Image.open(path)


def to_img(arr):
    return Image.fromarray(np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------- procedural noise on the sphere

def _hash(ix, iy, iz, seed):
    h = ix * 374761393 + iy * 668265263 + iz * 1274126177 + seed * 144665
    h = (h ^ (h >> 13)) * 1103515245
    h = h ^ (h >> 16)
    return (h & 0xFFFFFF).astype(np.float64) / float(0xFFFFFF)


def value_noise(x, y, z, seed):
    """Smooth 3D value noise in [-1, 1]."""
    with np.errstate(over='ignore'):
        xi, yi, zi = np.floor(x), np.floor(y), np.floor(z)
        fx, fy, fz = x - xi, y - yi, z - zi
        ix, iy, iz = xi.astype(np.int64), yi.astype(np.int64), zi.astype(np.int64)
        ux = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
        uy = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
        uz = fz * fz * fz * (fz * (fz * 6 - 15) + 10)
        out = 0.0
        for dx in (0, 1):
            wx = ux if dx else 1 - ux
            for dy in (0, 1):
                wy = uy if dy else 1 - uy
                for dz in (0, 1):
                    wz = uz if dz else 1 - uz
                    out = out + wx * wy * wz * _hash(ix + dx, iy + dy, iz + dz, seed)
    return out * 2.0 - 1.0


def fbm(x, y, z, seed, octaves=6, lacunarity=2.0, gain=0.5):
    total = 0.0
    amp = 1.0
    norm = 0.0
    for k in range(octaves):
        total = total + amp * value_noise(x, y, z, seed + k * 101)
        norm += amp
        x, y, z = x * lacunarity, y * lacunarity, z * lacunarity
        amp *= gain
    return total / norm


def sphere_grid(w, h):
    lon = (np.arange(w) + 0.5) / w * 2 * np.pi - np.pi
    lat = np.pi / 2 - (np.arange(h) + 0.5) / h * np.pi
    lon, lat = np.meshgrid(lon, lat)
    return lon, lat, np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)


def zonal_field(w, h, seed, scale, stretch, octaves=6, warp=0.0):
    """Noise elongated along latitude circles, like zonal winds on a planet."""
    lon, lat, x, y, z = sphere_grid(w, h)
    px, py, pz = x * scale, y * scale, z * scale * stretch
    if warp:
        wx = fbm(px + 13.1, py, pz, seed + 7, 4)
        wz = fbm(px, py + 7.7, pz, seed + 9, 4)
        px, pz = px + warp * wx, pz + warp * wz * stretch * 0.3
    return lat, fbm(px, py, pz, seed, octaves)


# ---------------------------------------------------------------- procedural maps

def venus_clouds():
    """Sulphuric-acid cloud deck: pale cream with faint zonal streaks, the dark Y and polar collars."""
    lat, streak = zonal_field(W, H, 11, 2.2, 6.0, 6, warp=0.8)
    lon = sphere_grid(W, H)[0]
    _, broad = zonal_field(W, H, 23, 1.2, 2.5, 4, warp=1.2)
    latd = np.degrees(lat)
    # the Y feature: a band at the equator opening into two arms toward the west
    arm = np.clip(-(lon - 0.6) / np.pi, 0, 1)
    y_shape = (np.exp(-((latd - 22 * arm) / 9.0) ** 2) + np.exp(-((latd + 22 * arm) / 9.0) ** 2)) * 0.5
    y_shape = np.maximum(y_shape, np.exp(-(latd / 8.0) ** 2) * (1 - arm) * 0.8)
    collar = np.exp(-((np.abs(latd) - 62) / 6.0) ** 2)
    cap = np.clip((np.abs(latd) - 68) / 15.0, 0, 1)
    shade = 0.80 + 0.06 * streak + 0.07 * broad - 0.07 * y_shape - 0.06 * collar + 0.06 * cap
    shade = np.clip(shade, 0, 1)
    base = np.array([0.98, 0.90, 0.72])
    tint = np.array([0.90, 0.80, 0.58])
    mix = np.clip((0.86 - shade) * 4.0, 0, 1)[..., None]
    rgb = shade[..., None] * (base * (1 - mix) + tint * mix) / 0.86
    return to_img(np.clip(rgb, 0, 1))


def uranus_map():
    """Pale cyan methane haze with very soft bands and a brighter polar hood."""
    lat, bands = zonal_field(W, H, 31, 1.6, 9.0, 5, warp=0.4)
    latd = np.degrees(lat)
    stripes = 0.5 + 0.5 * np.cos(np.radians(latd) * 9.0 + bands * 1.5)
    hood = np.clip((latd - 40) / 30.0, 0, 1) ** 1.5
    shade = 0.90 + 0.025 * stripes + 0.015 * bands + 0.07 * hood - 0.04 * (np.abs(latd) / 90.0) ** 2
    base = np.array([0.66, 0.85, 0.89])
    rgb = shade[..., None] * base
    rgb = rgb + hood[..., None] * np.array([0.05, 0.03, 0.02])
    return to_img(np.clip(rgb, 0, 1))


def cmb_map(w=1024, h=512):
    """Model of the microwave background: Gaussian field with degree-scale spots, ±200 µK colour scale."""
    lon, lat, x, y, z = sphere_grid(w, h)
    field = 0.0
    for k, (scale, amp) in enumerate([(3, 0.35), (6, 0.5), (12, 0.8), (24, 1.0), (48, 0.7), (96, 0.35)]):
        field = field + amp * value_noise(x * scale, y * scale, z * scale, 400 + k * 17)
    field = field / np.std(field)
    t = np.clip(field / 3.0, -1, 1)
    stops = np.array([[-1.0, 0.0, 0.0, 0.35], [-0.5, 0.0, 0.45, 0.95], [-0.15, 0.55, 0.85, 1.0],
                      [0.0, 0.98, 0.95, 0.85], [0.2, 1.0, 0.75, 0.3], [0.55, 0.95, 0.35, 0.05],
                      [1.0, 0.55, 0.0, 0.0]])
    rgb = np.stack([np.interp(t, stops[:, 0], stops[:, c]) for c in (1, 2, 3)], axis=-1)
    return to_img(rgb)


# ---------------------------------------------------------------- adapted maps

def pluto_map():
    src = npm_image(ASTRAEUS_TGZ, 'astraeus', 'src/textures/pluto-4k.jpg').convert('RGB')
    arr = np.asarray(src.resize((W, H), Image.LANCZOS)).astype(np.float64) / 255.0
    lum = arr.mean(axis=2)
    # per column, the lowest row of photographed ground (the south was unlit at the flyby)
    good = lum > 0.16
    rows = np.arange(H)
    edge = np.array([rows[good[:, c]].max() if good[:, c].any() else H // 2 for c in range(W)], dtype=np.float64)
    kernel = np.ones(31) / 31.0
    edge = np.convolve(np.concatenate([edge[-15:], edge, edge[:15]]), kernel, mode='valid')
    edge = np.minimum(edge, np.array([rows[good[:, c]].max() if good[:, c].any() else H // 2 for c in range(W)]))
    colour = np.zeros((W, 3))
    for c in range(W):
        top = int(max(0, edge[c] - 70))
        bottom = int(max(top + 1, edge[c] - 20))
        colour[c] = np.median(arr[top:bottom, c], axis=0)
    wide = np.ones(401) / 401.0
    overall = np.median(colour, axis=0)
    for k in range(3):
        smooth = np.convolve(np.concatenate([colour[-200:, k], colour[:, k], colour[:200, k]]), wide, 'valid')
        colour[:, k] = 0.5 * smooth + 0.5 * overall[k]
    lon, lat, x, y, z = sphere_grid(W, H)
    grain = 0.5 * fbm(x * 4, y * 4, z * 4, 77, 3) + 0.5 * fbm(x * 18, y * 18, z * 18, 78, 5)
    depth = rows[:, None] - edge[None, :]
    polar = np.clip(depth / (H * 0.4), 0, 1)
    tone = 1.0 + 0.18 * grain - 0.10 * polar
    fill = colour[None, :, :] * tone[..., None]
    alpha = np.clip((depth + 30.0) / 30.0, 0, 1)
    alpha = alpha * alpha * (3 - 2 * alpha)
    seam = Image.fromarray(((lum < 0.10) & (depth > -120)).astype(np.uint8) * 255)
    seam = np.asarray(seam.filter(ImageFilter.MaxFilter(5)).filter(_blur(3))).astype(np.float64) / 255.0
    alpha = np.maximum(alpha, seam)[..., None]
    return to_img(arr * (1 - alpha) + fill * alpha)


def _blur(radius):
    return ImageFilter.GaussianBlur(radius)


def saturn_ring():
    src = Image.open(fetch(WAKUSEI_RAW + 'saturn-ring-2048.webp', 'wak/saturn-ring-2048.webp')).convert('RGBA')
    strip = src.resize((1024, 1), Image.LANCZOS)
    return strip.resize((1024, 64), Image.NEAREST)


def earth_night():
    src = npm_image(EARTHVIS_TGZ, 'earthvis', 'dist/textures/earth_nightlights_2048x1024.jpg').convert('L')
    lum = np.asarray(src.resize((W, H), Image.LANCZOS)).astype(np.float64) / 255.0
    lum = np.clip(lum * 1.6, 0, 1) ** 1.05
    warm = np.array([1.0, 0.80, 0.52])
    return to_img(lum[..., None] * warm)


def earth_normal(size=(1024, 512)):
    topo = npm_image(EARTHVIS_TGZ, 'earthvis', 'dist/textures/topography_2048x1024.png').convert('L')
    h = np.asarray(topo.resize(size, Image.LANCZOS)).astype(np.float64) / 255.0
    strength = 6.0
    dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * strength
    dy = (np.vstack([h[1:], h[-1:]]) - np.vstack([h[:1], h[:-1]])) * strength
    n = np.stack([-dx, dy, np.ones_like(h)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return to_img(n * 0.5 + 0.5)


def sky_map():
    src = npm_image(ASTRAEUS_TGZ, 'astraeus', 'src/textures/milky-way.jpg').convert('RGB')
    arr = np.asarray(src.resize((4096, 2048), Image.LANCZOS)).astype(np.float64) / 255.0
    arr = np.clip(arr, 0, 1) ** 1.15 * 0.62
    return to_img(arr)


def build():
    sizes = {}
    sizes['sun.webp'] = save('sun.webp', resized(wakusei('sun')))
    sizes['mercury.webp'] = save('mercury.webp', resized(wakusei('mercury')), quality=74)
    sizes['venus.webp'] = save('venus.webp', venus_clouds())
    day = npm_image(EARTHVIS_TGZ, 'earthvis', 'dist/textures/earth_color_4096x2048.jpg')
    sizes['earth_day.webp'] = save('earth_day.webp', resized(day))
    sizes['earth_night.webp'] = save('earth_night.webp', earth_night())
    clouds = npm_image(EARTHVIS_TGZ, 'earthvis', 'dist/textures/earth_clouds_4096x2048.jpg').convert('L')
    clouds = clouds.resize((W, H), Image.LANCZOS).convert('RGB')
    sizes['earth_clouds.webp'] = save('earth_clouds.webp', clouds, quality=74)
    spec = npm_image(EARTHVIS_TGZ, 'earthvis', 'dist/textures/specular_map_2048x1024.jpg').convert('L')
    sizes['earth_spec.webp'] = save('earth_spec.webp', spec.resize((1024, 512), Image.LANCZOS).convert('RGB'))
    sizes['earth_normal.webp'] = save('earth_normal.webp', earth_normal())
    sizes['moon.webp'] = save('moon.webp', resized(wakusei('moon')))
    sizes['mars.webp'] = save('mars.webp', resized(wakusei('mars')), quality=74)
    sizes['jupiter.webp'] = save('jupiter.webp', resized(wakusei('jupiter')))
    sizes['saturn.webp'] = save('saturn.webp', resized(wakusei('saturn')))
    sizes['saturn_ring.webp'] = save('saturn_ring.webp', saturn_ring(), lossless=True)
    sizes['uranus.webp'] = save('uranus.webp', uranus_map())
    sizes['neptune.webp'] = save('neptune.webp', resized(wakusei('neptune')))
    sizes['pluto.webp'] = save('pluto.webp', pluto_map())
    sizes['ceres.webp'] = save('ceres.webp', resized(wakusei('ceres'), (1024, 512)), quality=78)
    sizes['sky.webp'] = save('sky.webp', sky_map(), quality=82)
    sizes['cmb.webp'] = save('cmb.webp', cmb_map(), quality=75)
    return sizes
