"""Private SSH transfer helper. Uses the versioned corpus manifest as trust anchor."""
import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def manifest(root):
    items = json.loads((root / 'corpus/manifest.json').read_text(encoding='utf8'))
    for name, info in items.items():
        if not re.fullmatch(r'backend/(?:\.cache/sec_[a-z_]+/[A-Za-z0-9_.-]+|data/duomind_sec_research\.sqlite3)', name):
            raise ValueError(f'Unexpected corpus path: {name}')
        path = root / name
        if path.resolve() != path or not re.fullmatch('[a-f0-9]{64}', info['sha256']):
            raise ValueError(name)
    if not items:
        raise ValueError('Empty corpus')
    return items


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_file(path, info):
    if path.stat().st_size != info['bytes'] or sha(path) != info['sha256']:
        raise ValueError(f'SHA-256 mismatch: {path.name}')


def pack(root, archive):
    items = manifest(root)
    with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        for name, info in items.items():
            check_file(root / name, info)
            z.write(root / name, name)
    print(archive.stat().st_size, 'bytes, SHA-256', sha(archive))


def unpack(root, archive, expected, verify_only=False):
    if not re.fullmatch('[0-9a-f]{64}', expected) or sha(archive) != expected:
        raise ValueError('Archive SHA-256 mismatch')
    items = manifest(root)
    with zipfile.ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(items):
            raise ValueError('Archive inventory mismatch')
        for name, info in items.items():
            if z.getinfo(name).file_size != info['bytes']:
                raise ValueError(name)
            dest = root / name
            if not verify_only and dest.exists():
                check_file(dest, info)
                continue
            if verify_only:
                with z.open(name) as src:
                    if hashlib.file_digest(src, 'sha256').hexdigest() != info['sha256']:
                        raise ValueError(name)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
                temp = Path(folder) / 'part'
                with z.open(name) as src, temp.open('xb') as out:
                    shutil.copyfileobj(src, out)
                check_file(temp, info)
                os.link(temp, dest)
    print(len(items), 'files match the trusted manifest')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('pack', 'verify', 'restore'))
    parser.add_argument('archive', type=Path)
    parser.add_argument('expected_sha256', nargs='?')
    args = parser.parse_args()
    if args.mode == 'pack':
        pack(ROOT, args.archive)
    elif not args.expected_sha256:
        parser.error('Supply SHA-256 observed on the origin machine')
    else:
        unpack(ROOT, args.archive, args.expected_sha256.lower(), args.mode == 'verify')
