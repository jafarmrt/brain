import sqlite3
from contextlib import closing
from pathlib import Path

from django.core.management.base import BaseCommand

from ingest.synthetic import generate


class Command(BaseCommand):
    help = ("Write a synthetic sales export (.xlsx) with the real export's columns. All values are invented. "
            "With --out ending in .sqlite3 it plays the part of the Rahkaran database (view name: sales).")

    def add_arguments(self, parser):
        parser.add_argument("--out", default="../data/synthetic/sales.xlsx")
        parser.add_argument("--first-year", type=int, default=1391)
        parser.add_argument("--end", default="1405/08/25", help="Last date (Jalali).")
        parser.add_argument("--invoices-per-year", type=int, default=1500)
        parser.add_argument("--seed", type=int, default=7)

    def handle(self, out, first_year, end, invoices_per_year, seed, **options):
        frame = generate(first_year=first_year, end=end, invoices_per_year=invoices_per_year, seed=seed)
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".sqlite3":
            with closing(sqlite3.connect(path)) as connection:
                frame.to_sql("sales", connection, index=False, if_exists="replace")
        else:
            frame.to_excel(path, index=False)
        self.stdout.write(f"{len(frame)} rows written to {path}")
