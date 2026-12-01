"""Small Telegram Bot API adapter. Browser simulation never calls this client."""

import json
import uuid
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings

from . import services
from .models import Product, Workspace


class TelegramError(Exception):
    pass


class BotClient:
    def __init__(self, token, test=True):
        self.base = "https://api.telegram.org/bot" + token + ("/test/" if test else "/")

    def call(self, method, **params):
        request = Request(
            self.base + method, data=json.dumps(params).encode(), headers={"Content-Type": "application/json"}
        )
        try:
            with urlopen(request, timeout=35 if method == "getUpdates" else 6) as response:
                result = json.load(response)
        except (URLError, TimeoutError, ValueError):
            raise TelegramError("Telegram request failed; token and request URL omitted") from None
        if not result.get("ok"):
            raise TelegramError("Telegram rejected " + method)
        return result["result"]

    def document(self, chat_id, filename, data):
        boundary = uuid.uuid4().hex
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{chat_id}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\n'
                "Content-Type: application/zip\r\n\r\n"
            ).encode()
            + data
            + f"\r\n--{boundary}--\r\n".encode()
        )
        request = Request(
            self.base + "sendDocument", data=body, headers={"Content-Type": "multipart/form-data; boundary=" + boundary}
        )
        try:
            with urlopen(request, timeout=6) as response:
                result = json.load(response)
        except (URLError, TimeoutError, ValueError):
            raise TelegramError("Telegram document delivery failed") from None
        if not result.get("ok"):
            raise TelegramError("Telegram rejected document delivery")


def catalog_message(client, chat_id):
    products = Product.objects.filter(active=True).order_by("price")
    keyboard = [[{"text": f"{p.title} · {p.price} Stars", "callback_data": "buy:" + p.sku}] for p in products]
    keyboard.append([{"text": "Мои покупки", "callback_data": "orders"}])
    client.call(
        "sendMessage",
        chat_id=chat_id,
        text="Практика — рабочие шаблоны. Выберите набор или доступ ко всей библиотеке на 30 дней. Продление вручную. /terms — условия, /paysupport — помощь с оплатой.",
        reply_markup={"inline_keyboard": keyboard},
    )


def send_access(client, workspace, order):
    grant = order.grant
    until = grant.ends_at.strftime("%d.%m.%Y %H:%M UTC") if grant.ends_at else "без ограничения срока"
    client.call(
        "sendMessage",
        chat_id=workspace.telegram_id,
        text=f"Оплата подтверждена. Заказ {str(order.id)[:8].upper()}. Доступ: {until}.",
        reply_markup={
            "inline_keyboard": [
                [{"text": "Скачать материалы", "callback_data": "download:" + str(order.id)}],
                [{"text": "Мои покупки", "callback_data": "orders"}],
            ]
        },
    )


def handle_update(client, update):
    query = update.get("pre_checkout_query")
    if query:
        try:
            workspace = Workspace.objects.get(telegram_id=query["from"]["id"], is_demo=False)
            order_id = uuid.UUID(query["invoice_payload"].removeprefix("shop:"))
            services.precheckout(workspace, order_id, query["total_amount"], query["currency"], query["from"]["id"])
        except (Workspace.DoesNotExist, services.ShopError, KeyError, ValueError):
            client.call(
                "answerPreCheckoutQuery",
                pre_checkout_query_id=query["id"],
                ok=False,
                error_message="Счёт недоступен или его параметры изменились. Создайте новый счёт.",
            )
        else:
            client.call("answerPreCheckoutQuery", pre_checkout_query_id=query["id"], ok=True)
        return
    callback = update.get("callback_query")
    message = update.get("message") or (callback or {}).get("message") or {}
    sender = (callback or {}).get("from") or message.get("from") or {}
    user_id = sender.get("id")
    if not isinstance(user_id, int) or message.get("chat", {}).get("type") != "private":
        return
    workspace, _ = Workspace.objects.get_or_create(telegram_id=user_id, defaults={"is_demo": False})
    payment = message.get("successful_payment")
    if payment:
        order_id = uuid.UUID(payment["invoice_payload"].removeprefix("shop:"))
        order, _ = services.settle(
            workspace,
            order_id,
            payment["telegram_payment_charge_id"],
            payment["total_amount"],
            payment["currency"],
            user_id,
        )
        send_access(client, workspace, order)
        return
    if callback:
        client.call("answerCallbackQuery", callback_query_id=callback["id"])
        data = callback.get("data", "")
        if data.startswith("buy:"):
            order = services.create_order(workspace, data[4:])
            client.call(
                "sendInvoice",
                chat_id=user_id,
                title=order.title[:32],
                description=order.product.description[:255],
                payload="shop:" + str(order.id),
                currency="XTR",
                provider_token="",
                prices=[{"label": order.title, "amount": order.amount}],
                start_parameter="shop",
            )
            return
        if data.startswith("download:"):
            order, data = services.content(workspace, uuid.UUID(data[9:]))
            client.document(user_id, order.product_id + "-templates.zip", data)
            return
        if data == "orders":
            orders = services.snapshot(workspace)["orders"]
            rows = [f"{o['number']} · {o['title']} · {o['status_label']}" for o in orders[:10]]
            keyboard = [
                [{"text": "Скачать: " + o["title"], "callback_data": "download:" + o["id"]}]
                for o in orders[:10]
                if o["access"]
            ]
            client.call(
                "sendMessage",
                chat_id=user_id,
                text="\n".join(rows) or "У вас пока нет покупок.",
                reply_markup={"inline_keyboard": keyboard},
            )
            return
    text = message.get("text", "")
    if text.startswith("/paysupport") or text.startswith("/support"):
        client.call("sendMessage", chat_id=user_id, text=settings.SUPPORT_CONTACT)
    elif text.startswith("/terms"):
        client.call(
            "sendMessage",
            chat_id=user_id,
            text="Демонстрационные цифровые материалы. Разовые наборы доступны без срока; библиотека — 30 дней с ручным продлением. Выдача после successful_payment. По вопросам оплаты: /paysupport. В тестовой среде используются тестовые Stars.",
        )
    else:
        catalog_message(client, user_id)
