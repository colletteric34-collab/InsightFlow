"""Command line: `insightflow generate`, `insightflow import`, `insightflow init-db`."""
import argparse
from pathlib import Path

from insightflow import db as dbmod
from insightflow.config import settings
from insightflow.generate import generate
from insightflow.ingest import import_csv
from insightflow.logging_setup import setup_logging


def main(argv=None):
    p = argparse.ArgumentParser(prog="insightflow")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="create SIMULATED CSV data")
    g.add_argument("--out", default="data/raw")
    g.add_argument("--days", type=int, default=365)
    g.add_argument("--no-dip", action="store_true", help="skip the demo install slump")
    sub.add_parser("init-db", help="create tables")
    i = sub.add_parser("import", help="validate and load CSV files")
    i.add_argument("--dir", default="data/raw")
    sub.add_parser("analyze", help="print this week's summary and unusual changes")
    a = p.parse_args(argv)
    setup_logging(settings.log_level)

    if a.cmd == "generate":
        print(generate(Path(a.out), days=a.days, inject_dip=not a.no_dip))
    elif a.cmd == "init-db":
        dbmod.Base.metadata.create_all(dbmod.engine)
        print("tables ready")
    elif a.cmd == "import":
        dbmod.Base.metadata.create_all(dbmod.engine)
        with dbmod.SessionLocal() as s:
            for kind in ("jobs", "expenses"):
                r = import_csv(s, Path(a.dir) / f"{kind}.csv", kind)
                print(f"{kind}: {r.status} read={r.rows_read} loaded={r.rows_loaded} "
                      f"duplicate={r.rows_duplicate} rejected={r.rows_rejected}"
                      + (f" error={r.error}" if r.error else ""))


    elif a.cmd == "analyze":
        import json
        from insightflow.analysis import summary
        with dbmod.SessionLocal() as s:
            print(json.dumps(summary(s), indent=2, default=str))


if __name__ == "__main__":
    main()
