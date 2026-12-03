from datetime import timedelta

from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone

from shop.models import Workspace


class Command(BaseCommand):
    def handle(self, *args, **options):
        count, _ = Workspace.objects.filter(
            is_demo=True, telegram_id__isnull=True, created_at__lt=timezone.now() - timedelta(days=2)
        ).delete()
        Session.objects.filter(expire_date__lt=timezone.now()).delete()
        self.stdout.write(f"Removed {count} expired demo records")
