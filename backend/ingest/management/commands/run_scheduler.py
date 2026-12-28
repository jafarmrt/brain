import logging
import time

from django.core.management.base import BaseCommand
from django.db import DatabaseError, InterfaceError, close_old_connections, connection

from ingest import sync

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run the Rahkaran refresh schedule and the refreshes people ask for. Keeps running."

    def add_arguments(self, parser):
        parser.add_argument("--every", type=int, default=5, help="Seconds between two rounds.")

    def handle(self, every, **options):
        self.stdout.write("Scheduler started.")
        while True:
            try:
                close_old_connections()
                batch = sync.tick()
                if batch is not None:
                    self.stdout.write(f"{batch.get_job_display()}: {batch.get_status_display()} — {batch.message}")
            except (DatabaseError, InterfaceError):  # the app's own database is away; it will be back
                log.exception("Scheduler could not reach its database")
                connection.close()
            except Exception:
                log.exception("Scheduler round failed")
            time.sleep(every)
