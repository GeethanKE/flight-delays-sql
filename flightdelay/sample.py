"""Cut a small real sample from the earliest monthly file: python -m flightdelay.sample"""
import csv
import random

from . import config
from .load import COLUMNS, header_positions, normalise_date, open_csv

ROWS = 1000


def main() -> None:
    target = config.ROOT / "data" / "sample" / "flights_sample.csv"
    rng = random.Random(0)
    with target.open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow([names[0] for names in COLUMNS.values()])
        for path in sorted(config.RAW_DIR.glob("ontime_*.zip"))[:1]:
            with open_csv(path) as stream:
                reader = csv.reader(stream)
                positions = header_positions(next(reader))
                chosen = []  # reservoir sample: one pass, constant memory
                for i, row in enumerate(reader):
                    if i < ROWS:
                        chosen.append(row)
                    elif (j := rng.randrange(i + 1)) < len(chosen):
                        chosen[j] = row
            for row in sorted(chosen, key=lambda r: (normalise_date(r[positions[0]]), r[positions[1]])):
                row[positions[0]] = normalise_date(row[positions[0]])
                writer.writerow([row[i] for i in positions])
    print(target, target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
