from django.core.management.base import BaseCommand, CommandError

from ingest import sync


class Command(BaseCommand):
    help = "Refresh from Rahkaran now. The first load is `--job full`; the schedule starts after it."

    def add_arguments(self, parser):
        parser.add_argument("--job", choices=sync.JOBS, default="window")
        parser.add_argument("--confirm-delete", action="store_true",
                            help="Allow deleting stored lines that Rahkaran no longer has, beyond the safety limits.")

    def handle(self, job, confirm_delete, **options):
        try:
            batch = sync.run_now(job, confirm_delete=confirm_delete)
        except sync.NotNow as exc:
            raise CommandError(str(exc))
        for issue in batch.issues.all():
            samples = f": {'، '.join(issue.samples)}" if issue.code in ("reconciliation", "months_reread") else ""
            self.stdout.write(f"[{issue.get_severity_display()}] {issue.message} ({issue.count}){samples}")
        self.stdout.write(f"{batch.get_status_display()}: {batch.message}")
        if batch.status == "failed":
            raise CommandError(batch.message)
