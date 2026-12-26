"""Bring the database up to date, and optionally retrain.

    python -m flightdelay.update --retrain                 # new months from BTS
    python -m flightdelay.update --start 2025-01 --mirror  # first load of 2025

It looks for months after the newest one loaded, and re-downloads the last
--refresh months because BTS can revise them. Safe to run on a schedule.
"""
import argparse
from datetime import date

from . import db, train
from .download import NotPublished, download, month_range
from .load import load_file


def next_month(month: str) -> str:
    year, number = int(month[:4]), int(month[5:7])
    return f"{year + number // 12}-{number % 12 + 1:02d}"


def months_to_fetch(loaded: list[str], start: str | None, today: date, refresh: int) -> list[tuple[str, bool]]:
    """(month, force re-download) pairs, oldest first."""
    last_complete = f"{today.year - (today.month == 1)}-{(today.month - 2) % 12 + 1:02d}"
    recent = set(sorted(loaded)[-refresh:]) if refresh > 0 else set()
    first = start or (next_month(max(loaded)) if loaded else None)
    if first is None:
        raise ValueError("database is empty: pass --start YYYY-MM")
    new = [(m, False) for m in month_range(first, last_complete) if m not in loaded]
    return sorted([(m, True) for m in recent] + new)


def update(start: str | None = None, mirror: bool = False, refresh: int = 0, today: date | None = None,
           fetch=download) -> list[dict]:
    results = []
    with db.connect(autocommit=True) as conn:
        conn.execute(db.SCHEMA.read_text())
        loaded = [f"{row[0]:%Y-%m}" for row in conn.execute("SELECT source_month FROM load_log")]
        for month, force in months_to_fetch(loaded, start, today or date.today(), refresh):
            try:
                path = fetch(month, mirror=mirror, force=force)
            except NotPublished as error:
                print(error)
                if month in loaded:
                    continue
                break  # BTS publishes in order, so later months will not exist either
            result = load_file(conn, path)
            print(result)
            results.append(result)
        if any(not r["skipped"] for r in results):
            conn.execute((db.SCHEMA.parent / "indexes.sql").read_text())
            conn.execute("VACUUM (ANALYZE)")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", help="first month to fetch, YYYY-MM (needed for an empty database)")
    parser.add_argument("--mirror", action="store_true")
    parser.add_argument("--refresh", type=int, default=0, help="re-download this many recent months")
    parser.add_argument("--retrain", action="store_true", help="retrain if anything changed")
    args = parser.parse_args()
    results = update(args.start, args.mirror, args.refresh)
    if args.retrain and any(not r["skipped"] for r in results):
        train.run()
        print("retrained; restart the API to pick up the new model")


if __name__ == "__main__":
    main()
