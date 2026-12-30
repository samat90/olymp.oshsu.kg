#!/usr/bin/env python3
"""Seal a content folder for the web server.

    python3 scripts/dev/seal.py problemsets path/to/monthly202703
    python3 scripts/dev/seal.py courses path/to/python
    python3 scripts/dev/seal.py quizzes path/to/geografiya
    python3 scripts/dev/seal.py pages path/to/guide

Writes content/<kind>/<folder name>.sealed (build/ is left out). The server unpacks it into its private content
folder: problem sets are added by scripts/server/import_problemsets.sh, courses and quizzes by load_courses and
load_quizzes, files (kind "files") are the sources of course file blocks. The key is server-config/content_key.pub;
without it the key is taken from https://olymp.oshsu.kg/content-key.pub and saved there.
Needs the Python package cryptography.
"""
import argparse
import importlib.util
import os
import subprocess
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location('sealed_content',
                                               os.path.join(ROOT, 'judge', 'utils', 'sealed_content.py'))
sealed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sealed)

KINDS = ('problemsets', 'courses', 'quizzes', 'files', 'pages')
KEY_FILE = os.path.join(ROOT, 'server-config', 'content_key.pub')
KEY_URL = 'https://olymp.oshsu.kg/content-key.pub'
OUT_DIR = os.path.join(ROOT, 'content')


def fail(message):
    print('Ошибка: ' + message, file=sys.stderr)
    sys.exit(1)


def public_key(path):
    if os.path.exists(path):
        return open(path, encoding='utf-8').read()
    print('Ключа %s нет, беру с сайта: %s' % (os.path.relpath(path, ROOT), KEY_URL))
    try:
        text = urllib.request.urlopen(KEY_URL, timeout=30).read().decode('utf-8')
    except OSError as e:
        fail('сайт не отдал ключ (%s)' % e)
    raw = sealed.parse_public_key(text)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# olymp.oshsu.kg, fingerprint %s\n' % sealed.fingerprint(raw))
        f.write(text.strip() + '\n')
    print('Ключ сохранён, отпечаток %s.' % sealed.fingerprint(raw))
    return open(path, encoding='utf-8').read()


def tracked(path):
    """True if git tracks any file under path."""
    try:
        out = subprocess.run(['git', '-C', ROOT, 'ls-files', '--', os.path.abspath(path)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False).stdout
    except OSError:
        return False
    return bool(out.strip())


def main():
    parser = argparse.ArgumentParser(description='seal a content folder for the server')
    parser.add_argument('kind', choices=KINDS)
    parser.add_argument('folder')
    parser.add_argument('--key', default=KEY_FILE, help='public key file (default server-config/content_key.pub)')
    parser.add_argument('--out', help='sealed file (default content/<kind>/<name>.sealed)')
    args = parser.parse_args()

    folder = os.path.abspath(args.folder)
    name = os.path.basename(folder.rstrip(os.sep))
    if not os.path.isdir(folder):
        fail('нет папки %s' % args.folder)
    if not name.replace('_', '').replace('-', '').isalnum():
        fail('имя папки — только латинские буквы, цифры, _ и -: %s' % name)
    if tracked(folder):
        fail('папка %s уже в git' % args.folder)
    if args.kind == 'problemsets' and os.path.isdir(os.path.join(ROOT, 'problemsets', name)):
        fail('набор %s уже есть в problemsets/' % name)
    key_text = public_key(args.key)
    out = args.out or os.path.join(OUT_DIR, args.kind, name + sealed.SUFFIX)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    blob = sealed.seal(folder, key_text)
    with open(out, 'wb') as f:
        f.write(blob)
    print('%s: %d КБ, ключ %s' % (os.path.relpath(out, ROOT), len(blob) // 1024, sealed.blob_fingerprint(blob)))


if __name__ == '__main__':
    main()
