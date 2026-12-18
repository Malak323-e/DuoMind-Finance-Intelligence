"""Run from backend/: python -m duomind_research.cli --bank JPM --year 2025"""
import argparse
from pathlib import Path
from .indexer import BANKS, YEARS, index_all, status


def main():
    parser = argparse.ArgumentParser(description="Indexer le cache de rapports SEC pour DuoMind RAG")
    parser.add_argument("--bank", choices=BANKS)
    parser.add_argument("--year", type=int, choices=YEARS)
    parser.add_argument("--all", action="store_true", help="Indexer toutes les banques et années")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if not args.status and not args.all and args.bank is None:
        parser.error("Précise --bank JPM [--year 2025] ou --all (indexation globale)")
    root = Path(__file__).resolve().parents[1]
    db = root / "data" / "duomind_sec_research.sqlite3"
    if args.status:
        print(status(db))
        return
    for item in index_all(root, db, args.bank, args.year):
        print(item)
    print("INDEX", status(db))


if __name__ == "__main__":
    main()
