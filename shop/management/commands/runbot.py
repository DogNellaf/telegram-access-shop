import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from shop.models import BotCursor
from shop.services import ShopError
from shop.telegram import BotClient, TelegramError, handle_update


class Command(BaseCommand):
    def handle(self, *args, **options):
        if not settings.TELEGRAM_TOKEN:
            raise CommandError("Set TELEGRAM_TOKEN for a dedicated bot")
        client = BotClient(settings.TELEGRAM_TOKEN, settings.TELEGRAM_TEST_MODE)
        self.stdout.write("Telegram bot polling started (test=" + str(settings.TELEGRAM_TEST_MODE) + ")")
        while True:
            close_old_connections()
            cursor, _ = BotCursor.objects.get_or_create(name="telegram")
            try:
                updates = client.call(
                    "getUpdates",
                    offset=cursor.value,
                    timeout=25,
                    allowed_updates=["message", "callback_query", "pre_checkout_query"],
                )
                # Pre-checkout queries have a 10-second Telegram deadline.
                for update in sorted(updates, key=lambda u: "pre_checkout_query" not in u):
                    try:
                        handle_update(client, update)
                    except (ShopError, ValueError, KeyError):
                        self.stderr.write("Rejected an invalid or inaccessible bot action")
                if updates:
                    cursor.value = max(u["update_id"] for u in updates) + 1
                    cursor.save(update_fields=["value"])
            except TelegramError:
                self.stderr.write("Telegram unavailable; cursor retained for retry")
                time.sleep(2)
