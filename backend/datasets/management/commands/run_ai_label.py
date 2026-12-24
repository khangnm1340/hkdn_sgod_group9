from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.module_loading import import_string

from datasets.ai_label import run_task_predictions
from datasets.models import JobMode, Task


class Command(BaseCommand):
    help = "Run or retry pending predictions for an AI Label task."

    def add_arguments(self, parser):
        parser.add_argument("task_id", type=UUID)

    def handle(self, *args, task_id, **options):
        if not settings.AI_LABEL_PROVIDER:
            raise CommandError("Set AI_LABEL_PROVIDER to the prediction function's dotted path.")
        if not Task.objects.filter(pk=task_id, jobs__mode=JobMode.AI_LABEL).exists():
            raise CommandError("No AI Label jobs were found for this task.")
        provider = import_string(settings.AI_LABEL_PROVIDER)
        processed, failed = run_task_predictions(task_id, provider)
        self.stdout.write(f"Processed {processed} image(s).")
        if failed:
            raise CommandError(f"{failed} image(s) remain pending. Run this command again to retry.")
