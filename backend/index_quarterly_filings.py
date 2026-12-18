"""Index validated local quarterly filings, in resumable batches, in the Research DB."""
import argparse
from pathlib import Path

from duomind_research.quarterly_index import index_document, pending_documents


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.limit <= 18:
        parser.error("limit must be between 1 and 18")
    db = Path(__file__).resolve().parent / "data" / "duomind_sec_research.sqlite3"
    count = 0
    for entry in pending_documents():
        result = index_document(db, entry)
        if result["status"] == "indexed":
            count += 1
            print(f"{entry['ticker']} {entry['year']} Q{entry['quarter']}: {result['chunks']} passages", flush=True)
            if count >= args.limit:
                break
    print(f"Nouveaux rapports indexés : {count}", flush=True)


if __name__ == "__main__":
    main()
