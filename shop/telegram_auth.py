"""Validate Telegram Mini App identity. Never trust initDataUnsafe or URL user IDs."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from django.conf import settings

from .services import ShopError


def validate_init_data(raw):
    error = "Откройте магазин заново через меню Telegram-бота."
    if not settings.TELEGRAM_TOKEN or not isinstance(raw, str) or not raw or len(raw) > 8192:
        raise ShopError(error, 401)
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=30)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError
        signature = fields.pop("hash")
        if len(signature) != 64:
            raise ValueError
        check = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
        secret = hmac.new(b"WebAppData", settings.TELEGRAM_TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        issued = int(fields["auth_date"])
        age = time.time() - issued
        if age < -30 or age > settings.TELEGRAM_INIT_DATA_TTL:
            raise ValueError
        user = json.loads(fields["user"])
        if not isinstance(user, dict) or type(user.get("id")) is not int or not 0 < user["id"] < 2**52:
            raise ValueError
        return user["id"]
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise ShopError(error, 401) from None
