"""Sealed content: a folder packed into one file that only the web server can open.

content/<kind>/<name>.sealed is a gzipped tar of a folder encrypted for the server's key; the server unpacks it
into OLYMP_CONTENT_PRIVATE/<kind>/<name> (manage.py unseal_content). The server makes its key pair itself and
keeps the private key outside the site; the public key is at /content-key.pub and in server-config/content_key.pub.

Format: MAGIC | key fingerprint (8 bytes) | ephemeral X25519 public key (32) | nonce (12) | AES-256-GCM data.
The AES key is HKDF-SHA256 of the X25519 shared secret; the header is authenticated as associated data.

No Django imports: scripts/dev/seal.py loads this file directly.
"""
import base64
import hashlib
import io
import os
import shutil
import tarfile
import tempfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b'OLYMPSL1'
KEY_PREFIX = 'olymp-content-x25519'
SUFFIX = '.sealed'
SKIP = {'build', '__pycache__', '.git'}
MAX_SIZE = 500 * 1024 * 1024  # unpacked


class SealError(Exception):
    pass


def generate_private_key():
    """A new private key as PEM bytes."""
    return X25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _load_private(pem):
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, X25519PrivateKey):
        raise SealError('not an X25519 key')
    return key


def _raw_public(key):
    return key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def public_key_line(private_pem):
    """The one-line public key of a private key: 'olymp-content-x25519 <base64>'."""
    return '%s %s' % (KEY_PREFIX, base64.b64encode(_raw_public(_load_private(private_pem).public_key())).decode())


def parse_public_key(text):
    """Raw 32 bytes of a public key line (the first non-comment line of the text)."""
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split()
        if len(parts) != 2 or parts[0] != KEY_PREFIX:
            break
        try:
            raw = base64.b64decode(parts[1], validate=True)
        except ValueError:
            break
        if len(raw) != 32:
            break
        return raw
    raise SealError('not a content key (expected "%s <base64>")' % KEY_PREFIX)


def fingerprint(raw_public):
    return hashlib.sha256(raw_public).hexdigest()[:16]


def _aes_key(shared, ephemeral, recipient):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b'olymp content v1' + ephemeral + recipient).derive(shared)


def _tar(folder):
    """A gzipped tar of the folder: plain files and folders only, build output left out, stable order."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode='w:gz', compresslevel=9) as tar:
        for current, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d not in SKIP)
            for name in sorted(files):
                if name.endswith(('.pyc', '.log')) or name.endswith('-stress-fail.in'):
                    continue
                path = os.path.join(current, name)
                if os.path.islink(path) or not os.path.isfile(path):
                    continue
                arcname = os.path.relpath(path, folder).replace(os.sep, '/')
                info = tarfile.TarInfo(arcname)
                info.size = os.path.getsize(path)
                info.mode = 0o644
                info.mtime = 0
                with open(path, 'rb') as f:
                    tar.addfile(info, f)
    return data.getvalue()


def seal(folder, public_text):
    """The sealed bytes of a folder for the given public key line."""
    if not os.path.isdir(folder):
        raise SealError('no such folder: %s' % folder)
    recipient = parse_public_key(public_text)
    ephemeral = X25519PrivateKey.generate()
    ephemeral_raw = _raw_public(ephemeral.public_key())
    shared = ephemeral.exchange(X25519PublicKey.from_public_bytes(recipient))
    header = MAGIC + bytes.fromhex(fingerprint(recipient)) + ephemeral_raw
    nonce = os.urandom(12)
    body = AESGCM(_aes_key(shared, ephemeral_raw, recipient)).encrypt(nonce, _tar(folder), header)
    return header + nonce + body


def blob_fingerprint(blob):
    """Fingerprint of the key a sealed file was made for."""
    if blob[:len(MAGIC)] != MAGIC or len(blob) < len(MAGIC) + 8 + 32 + 12 + 16:
        raise SealError('not a sealed file')
    return blob[len(MAGIC):len(MAGIC) + 8].hex()


def open_sealed(blob, private_pem):
    """The gzipped tar inside a sealed file."""
    key = _load_private(private_pem)
    recipient = _raw_public(key.public_key())
    if blob_fingerprint(blob) != fingerprint(recipient):
        raise SealError('sealed for another key (%s, this server has %s)' %
                        (blob_fingerprint(blob), fingerprint(recipient)))
    start = len(MAGIC) + 8
    ephemeral_raw = blob[start:start + 32]
    nonce = blob[start + 32:start + 44]
    shared = key.exchange(X25519PublicKey.from_public_bytes(ephemeral_raw))
    try:
        return AESGCM(_aes_key(shared, ephemeral_raw, recipient)).decrypt(nonce, blob[start + 44:], blob[:start + 32])
    except InvalidTag:
        raise SealError('the sealed file is damaged')


def unpack(tar_bytes, dest):
    """Unpack into a new folder dest (must not exist): only plain files and folders, nothing outside dest."""
    os.makedirs(dest)
    total = 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode='r:gz') as tar:
        for member in tar.getmembers():
            name = member.name
            parts = name.replace('\\', '/').split('/')
            if not name or name.startswith('/') or '..' in parts or ':' in parts[0]:
                raise SealError('bad path in the sealed file: %r' % name)
            if member.isdir():
                os.makedirs(os.path.join(dest, *parts), exist_ok=True)
                continue
            if not member.isfile():
                raise SealError('not a plain file in the sealed file: %r' % name)
            total += member.size
            if total > MAX_SIZE:
                raise SealError('the sealed file is too big')
            target = os.path.join(dest, *parts)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with tar.extractfile(member) as src, open(target, 'wb') as out:
                shutil.copyfileobj(src, out)


def unseal_into(blob, private_pem, dest):
    """Replace the folder dest with the contents of a sealed file (the old folder stays if anything fails)."""
    data = open_sealed(blob, private_pem)
    parent = os.path.dirname(os.path.abspath(dest))
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix='.unseal-', dir=parent)
    try:
        unpack(data, os.path.join(tmp, 'set'))
        if os.path.exists(dest):
            os.rename(dest, os.path.join(tmp, 'old'))
        os.rename(os.path.join(tmp, 'set'), dest)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def blob_digest(blob):
    return hashlib.sha256(blob).hexdigest()
