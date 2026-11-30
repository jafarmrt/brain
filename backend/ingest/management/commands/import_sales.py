from django.core.management.base import BaseCommand, CommandError

from ingest.pipeline import run_import
from ingest.sources import ExcelSource


class Command(BaseCommand):
    help = "Import a sales export (.xlsx) into the warehouse and print the data-quality report."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--mode", choices=["upsert", "replace_range"], default="upsert")

    def handle(self, path, mode, **options):
        batch = run_import(ExcelSource(path), mode=mode, file_name=path.rsplit("/", 1)[-1])
        for issue in batch.issues.all():
            self.stdout.write(f"[{issue.get_severity_display()}] {issue.message} ({issue.count})")
        self.stdout.write(f"{batch.get_status_display()}: {batch.message}")
        if batch.status == "failed":
            raise CommandError(batch.message)
