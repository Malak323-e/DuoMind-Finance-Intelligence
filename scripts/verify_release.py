"""Verify the offline snapshot and archived experimental outputs without running models."""
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
import sqlite3

from corpus import ROOT, verify


def archived(path: Path, base: Path, prefix: str = ""):
    count = 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        expected, name = line.split(maxsplit=1)
        if not name.startswith(prefix):
            continue
        target = (base / name).resolve()
        if not target.is_relative_to(ROOT):
            raise ValueError(name)
        with target.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(name)
        count += 1
    if not count:
        raise ValueError(path.name)
    print(path.relative_to(ROOT).as_posix(), prefix, count, "SHA-256 OK")


def main():
    verify()
    db = ROOT / "backend/data/duomind_sec_research.sqlite3"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity_check")
        print("SQLite integrity_check OK")
        for table in ("filings", "chunks", "quarterly_filings", "quarterly_chunks"):
            print(table, conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
    folder = ROOT / "preuves-etape54"
    archived(folder / "sauvegarde-54.19/SHA256SUMS.txt", ROOT, "preuves-etape54/benchmark")
    archived(folder / "stage54-v4-final/SHA256SUMS.txt", ROOT)
    prev = folder / "validation-54.21"
    archived(prev / "SHA256SUMS.txt", prev)
    if (ROOT / "SHA256SUMS.txt").exists():
        archived(ROOT / "SHA256SUMS.txt", ROOT)


if __name__ == "__main__":
    main()
