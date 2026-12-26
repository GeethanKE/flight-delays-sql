"""Download monthly BTS on-time files.

    python -m flightdelay.download 2025-01 2025-12            # official BTS site
    python -m flightdelay.download 2025-01 2025-12 --mirror   # pinned GitHub copy of 2025

Files already present and intact are skipped, so reruns are cheap.
"""
import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from . import config

BTS_URL = ("https://transtats.bts.gov/PREZIP/"
           "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip")
# Third-party copy of the 2025 BTS files, pinned to one commit and checked by SHA-256.
MIRROR = ("https://raw.githubusercontent.com/muhemircftc/Sothwest-Airlines-2025-Operational-Analysis/"
          "1f8e6dee430902bfa721fd8924162b3ed8e6bfe7/sample_dataset/{name}")
MIRROR_MANIFEST = Path(__file__).parent / "mirror_2025.json"


class NotPublished(Exception):
    """BTS has not released this month yet."""


def local_path(month: str, raw_dir: Path) -> Path:
    return raw_dir / f"ontime_{month}.zip"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def is_valid_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return any(n.lower().endswith(".csv") for n in archive.namelist()) and archive.testzip() is None
    except (OSError, zipfile.BadZipFile):
        return False


def month_range(start: str, end: str) -> list[str]:
    first = int(start[:4]) * 12 + int(start[5:]) - 1
    last = int(end[:4]) * 12 + int(end[5:]) - 1
    return [f"{i // 12}-{i % 12 + 1:02d}" for i in range(first, last + 1)]


def download(month: str, raw_dir: Path = config.RAW_DIR, mirror: bool = False,
             force: bool = False, url: str | None = None, retries: int = 3) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    target = local_path(month, raw_dir)
    expected = None
    if mirror:
        entry = json.loads(MIRROR_MANIFEST.read_text()).get(month)
        if entry is None:
            raise NotPublished(f"{month}: the mirror only holds 2025")
        url, expected = MIRROR.format(name=entry["name"]), entry["sha256"]
    url = url or BTS_URL.format(y=int(month[:4]), m=int(month[5:]))
    if target.exists() and not force and is_valid_zip(target) and (not expected or sha256(target) == expected):
        print(f"{month}: already downloaded")
        return target

    partial = target.with_suffix(".part")
    for attempt in range(1, retries + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "flight-delays/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
                while block := response.read(1 << 20):
                    out.write(block)
            if not is_valid_zip(partial):
                raise ValueError("response is not a zip containing a CSV")
            if expected and sha256(partial) != expected:
                raise ValueError("checksum mismatch")
            os.replace(partial, target)  # atomic: a half-written file never has the final name
            print(f"{month}: downloaded {target.stat().st_size / 1e6:.1f} MB")
            return target
        except urllib.error.HTTPError as error:
            partial.unlink(missing_ok=True)
            if error.code == 404:
                raise NotPublished(f"{month}: not published") from error
            if attempt == retries:
                raise
        except (urllib.error.URLError, OSError, ValueError):
            partial.unlink(missing_ok=True)
            if attempt == retries:
                raise
        time.sleep(2**attempt)
    raise AssertionError("unreachable")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start")
    parser.add_argument("end", nargs="?")
    parser.add_argument("--mirror", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    for month in month_range(args.start, args.end or args.start):
        download(month, mirror=args.mirror, force=args.force)


if __name__ == "__main__":
    main()
