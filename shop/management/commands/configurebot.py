from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from shop.telegram import BotClient, TelegramError, webapp_url


class Command(BaseCommand):
    help = "Configure the Telegram menu button to open the deployed Mini App."

    def handle(self, *args, **options):
        if not settings.TELEGRAM_TOKEN or not webapp_url():
            raise CommandError("Set TELEGRAM_TOKEN and a valid HTTPS TELEGRAM_WEBAPP_URL")
        client = BotClient(settings.TELEGRAM_TOKEN, settings.TELEGRAM_TEST_MODE)
        try:
            profile = client.call("getMe")
            client.call(
                "setChatMenuButton",
                menu_button={
                    "type": "web_app",
                    "text": "Магазин",
                    "web_app": {"url": webapp_url()},
                },
            )
        except TelegramError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write("Mini App menu configured for @" + profile["username"])
