"""Trusted manifest is distributed with source. Never update dates to defeat a TTL."""
import argparse, hashlib, json, os, re, shutil, tempfile, urllib.request
from pathlib import Path
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parents[1]

def matches(path, meta):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != meta["bytes"]:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == meta["sha256"]

def restore(path, meta, base):
    u = urlsplit(base)
    if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Base HTTPS publique requise")
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        item = Path(tmp)/"part"
        with urllib.request.urlopen(base.rstrip("/")+"/"+meta["sha256"], timeout=90) as src, item.open("xb") as out:
            if urlsplit(src.geturl()).scheme != "https":
                raise ValueError("HTTPS required")
            remaining = meta["bytes"]
            while chunk := src.read(min(1024*1024, remaining+1)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise ValueError("Taille inattendue")
                out.write(chunk)
        if not matches(item, meta):
            raise ValueError("SHA-256 incorrect")
        # Create without replacing an existing file.
        os.link(item, path)

def verify(base="", pack=None):
    manifest = json.loads((ROOT/"corpus/manifest.json").read_text(encoding="utf8"))
    for key, info in manifest.items():
        path = ROOT/key
        if not path.resolve().is_relative_to(ROOT/"backend") or not re.fullmatch("[0-9a-f]{64}",info["sha256"]):
            raise ValueError("Manifeste invalide")
        if not path.exists() and base:
            restore(path,info,base)
        if not matches(path,info):
            raise ValueError("Fichier absent ou incorrect, aucune substitution : "+key)
        if pack:
            pack.mkdir(parents=True,exist_ok=True)
            dst=pack/info["sha256"]
            if not dst.exists():
                shutil.copy2(path,dst)
            if not matches(dst,info):
                raise ValueError("Copie incorrecte")
    print(len(manifest),"fichiers du corpus verifies (SHA-256).")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--fetch",action="store_true")
    parser.add_argument("--pack",type=Path)
    args=parser.parse_args()
    verify(os.getenv("DUOMIND_CORPUS_BASE","") if args.fetch else "",args.pack)
