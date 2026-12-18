"""Check exactly the bytes prepared in the local Git index."""
from pathlib import Path
import hashlib
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LIST = "validation-54.23/GIT-SHA256SUMS.txt"
PRIVATE = ("academique/", "backend/.cache/", ".validation-temp/", "measurements/",
           "preuves-etape54/validation-54.21/", "duomind-private")
PATTERNS = {
    "key": rb"(?i)(gsk_[\w-]{20}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[a-z0-9_]{35}|AKIA[A-Z0-9]{16}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|sk-[\w-]{35})",
    "credential": rb"""(?i)(?:password|secret|api_key|token)\s*[:=]\s*['"][\w./+:=-]{12,}['"]|https?://[^/\s:@]+:[^/\s@]+@""",
    "user path": rb"(?i)(?:[a-z]:[/\\]+Users[/\\]+|/(?:Users|home)/[\w.-]+/)",
    "email": rb"(?i)[\w.%+-]+@[\w.-]+\.[a-z]{2,}",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main():
    if Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() != ROOT:
        raise SystemExit("Wrong repository")
    records = git("ls-files", "--stage", "-z").split(b"\0")[:-1]
    rows, flags = [], []
    expected = None
    total = 0
    process = subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    with process:
        for record in records:
            meta, raw = record.split(b"\t", 1)
            name = raw.decode()
            mode, oid, stage = meta.split()
            process.stdin.write(oid + b"\n")
            process.stdin.flush()
            _, kind, size = process.stdout.readline().split()
            if kind != b"blob" or int(size) > 5 * 1024 * 1024:
                process.kill()
                raise SystemExit("Unexpected object: " + name)
            data = process.stdout.read(int(size))
            if process.stdout.read(1) != b"\n":
                raise SystemExit("Invalid Git stream")
            total += len(data)
            path = Path(name)
            private = name.startswith(PRIVATE) and name != "preuves-etape54/validation-54.21/INVENTAIRE_DEPLOIEMENT.md"
            if (private or mode not in (b"100644", b"100755") or stage != b"0"
                    or path.suffix.lower() in (".db",".zip",".gz",".sqlite3",".key",".pem",".pfx",".ppk")
                    or set(path.parts) & {".next",".venv",".cache","node_modules","__pycache__"}
                    or (path.name.startswith(".env") and name not in (".env.example","backend/.env.example"))):
                flags.append((name,"private path or mode"))
            if name == LIST:
                expected = data
                continue
            for label, pattern in PATTERNS.items():
                for match in re.finditer(pattern, data):
                    if label == "email" and name in ("backend/tests/test_workspace_sec_cache.py",
                                                     "backend/tests/test_quarterly_metrics.py") and \
                            match.group().split(b"@")[1] in (b"local.invalid", b"university.edu"):
                        continue
                    flags.append((name,label))
                    break
            rows.append(hashlib.sha256(data).hexdigest() + "  " + name + "\n")
        process.stdin.close()
    if flags or not rows:
        print(flags)
        raise SystemExit("Review required")
    calculated = "".join(rows).encode()
    if sys.argv[1:] == ["--write"]:
        (ROOT / LIST).write_bytes(calculated)
    elif expected != calculated:
        raise SystemExit("Index differs from the approved file list")
    print(len(records), "files,", total, "bytes. Checked index contents.")


if __name__ == "__main__":
    main()
