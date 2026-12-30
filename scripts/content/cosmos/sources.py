"""Downloads with a local cache outside the repository."""
import hashlib
import io
import json
import os
import tarfile
import urllib.request
from pathlib import Path

CACHE = Path(os.environ.get('COSMOS_CACHE', str(Path(__file__).resolve().parents[4] / 'cosmos_cache')))
REPO = Path(__file__).resolve().parents[3]
DATA = REPO / 'resources' / 'games' / 'cosmos' / 'data'
TEX = REPO / 'resources' / 'games' / 'cosmos' / 'tex'

RAW = 'https://raw.githubusercontent.com/'
NPM = 'https://registry.npmjs.org/'

HYG_CSV = RAW + 'astronexus/HYG-Database/main/hyg/CURRENT/hygdata_v41.csv'
D3C = RAW + 'ofrohn/d3-celestial/master/data/'
OEC = RAW + 'OpenExoplanetCatalogue/oec_gzip/master/systems.xml.gz'
WAKUSEI_RAW = RAW + 'johnmorrisdotca/wakusei-planets/main/textures/'
THREE_GLOBE = RAW + 'vasturiano/three-globe/master/example/img/'
WAKUSEI_TGZ = NPM + '@johnmorrisdotca/wakusei-planets/-/wakusei-planets-1.5.2.tgz'
ASTRAEUS_TGZ = NPM + 'astraeus-data/-/astraeus-data-0.15.1.tgz'
EARTHVIS_TGZ = NPM + 'earth-visualization/-/earth-visualization-1.1.0.tgz'


def fetch(url, name):
    """Return the cached path of url, downloading it once."""
    path = CACHE / name
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print('download', url)
    request = urllib.request.Request(url, headers={'User-Agent': 'cosmos-data-build/1.0'})
    with urllib.request.urlopen(request, timeout=300) as response:
        body = response.read()
    tmp = path.with_suffix(path.suffix + '.part')
    tmp.write_bytes(body)
    tmp.rename(path)
    return path


def npm_member(url, name, member):
    """Bytes of one file inside an npm tarball (cached)."""
    tgz = fetch(url, 'npm/' + name + '.tgz')
    with tarfile.open(tgz) as archive:
        handle = archive.extractfile('package/' + member)
        return handle.read()


def npm_image(url, name, member):
    from PIL import Image
    return Image.open(io.BytesIO(npm_member(url, name, member)))


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump_json(name, value):
    """Write compact JSON deterministically and return its size."""
    DATA.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    path = DATA / name
    path.write_text(text, encoding='utf-8')
    return path.stat().st_size


def rnd(value, digits):
    """Round for JSON; integers stay compact."""
    value = round(float(value), digits)
    if value == int(value) and abs(value) < 1e15:
        return int(value)
    return value
