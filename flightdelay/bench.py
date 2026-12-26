"""Time every analysis query with and without the secondary indexes.

    python -m flightdelay.bench

It drops the indexes in sql/indexes.sql, measures, recreates them and measures again.
Do not run it against a database that is serving traffic.
"""
import json
import re
import statistics
import time
from pathlib import Path

from . import config, db

INDEXES = Path(__file__).parent / "sql" / "indexes.sql"
QUERIES = config.ROOT / "sql" / "analysis"


def index_names() -> list[str]:
    return re.findall(r"INDEX IF NOT EXISTS (\w+)", INDEXES.read_text())


def explain(conn, query: str, runs: int) -> dict:
    statement = "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + query
    conn.execute(statement)  # warm the cache; not counted
    times, plan = [], ""
    for _ in range(runs):
        lines = [row[0] for row in conn.execute(statement)]
        plan = "\n".join(lines)
        times.append(float(re.search(r"Execution Time: ([\d.]+)", plan).group(1)))
    return {"median_ms": statistics.median(times), "runs_ms": times, "plan": plan}


def measure(conn, runs: int) -> dict:
    conn.execute("VACUUM (ANALYZE) flights")
    return {p.stem: explain(conn, p.read_text(), runs) for p in sorted(QUERIES.glob("*.sql"))}


def main(runs: int = 5) -> None:
    with db.connect(autocommit=True) as conn:
        for name in index_names():
            conn.execute(f"DROP INDEX IF EXISTS {name}")
        before = measure(conn, runs)
        started = time.perf_counter()
        conn.execute(INDEXES.read_text())
        build_seconds = time.perf_counter() - started
        after = measure(conn, runs)
        sizes = conn.execute(
            "SELECT indexrelname, pg_size_pretty(pg_relation_size(indexrelid)) FROM pg_stat_user_indexes "
            "WHERE relname = 'flights' ORDER BY 1").fetchall()
        rows = conn.execute("SELECT count(*) FROM flights").fetchone()[0]
        version = conn.execute("SHOW server_version").fetchone()[0]

    config.REPORT_DIR.mkdir(exist_ok=True)
    lines = ["# Index benchmark", "",
             f"PostgreSQL {version}, {rows:,} rows. Median `EXPLAIN ANALYZE` execution time of {runs} "
             "warm-cache runs.", "",
             "| Query | Without (ms) | With (ms) | Speed-up |", "|---|---:|---:|---:|"]
    for name in before:
        b, a = before[name]["median_ms"], after[name]["median_ms"]
        lines.append(f"| {name} | {b:,.1f} | {a:,.1f} | {b / a:,.1f}x |")
    lines += ["", f"Building the indexes took {build_seconds:.1f} s.", "", "Index sizes: "
              + ", ".join(f"`{n}` {s}" for n, s in sizes) + "."]
    (config.REPORT_DIR / "index_benchmark.md").write_text("\n".join(lines) + "\n")
    (config.REPORT_DIR / "query_plans.txt").write_text("\n\n".join(
        f"===== {name} ({label}) =====\n{result[name]['plan']}"
        for name in before for label, result in (("without indexes", before), ("with indexes", after))) + "\n")
    (config.REPORT_DIR / "index_benchmark.json").write_text(json.dumps(
        {n: {"without": before[n]["runs_ms"], "with": after[n]["runs_ms"]} for n in before}, indent=1))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
