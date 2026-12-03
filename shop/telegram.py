"""Small Telegram Bot API adapter. Browser simulation never calls this client."""

import json
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from django.conf import settings

from . import services
from .models import Product, Workspace

USER_AGENT = "telegram-access-shop (+https://github.com/DogNellaf/telegram-access-shop)"


class TelegramError(Exception):
    pass


class BotClient:
    def __init__(self, token, test=True):
        self.base = settings.TELEGRAM_API_URL + "/bot" + token + ("/test/" if test else "/")

    def open(self, request, timeout):
        if settings.TELEGRAM_PROXY:
            proxy = settings.TELEGRAM_PROXY
            return build_opener(ProxyHandler({"http": proxy, "https": proxy})).open(request, timeout=timeout)
        return urlopen(request, timeout=timeout)

    def call(self, method, **params):
        request = Request(
            self.base + method,
            data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            with self.open(request, timeout=35 if method == "getUpdates" else 6) as response:
                result = json.load(response)
        except HTTPError as exc:
            raise TelegramError(f"Telegram {method} returned HTTP {exc.code}; request URL omitted") from None
        except (URLError, TimeoutError, ValueError) as exc:
            raise TelegramError(f"Telegram {method} failed ({type(exc).__name__}); request URL omitted") from None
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
            self.base + "sendDocument",
            data=body,
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary, "User-Agent": USER_AGENT},
        )
        try:
            with self.open(request, timeout=6) as response:
                result = json.load(response)
        except HTTPError as exc:
            raise TelegramError(f"Telegram sendDocument returned HTTP {exc.code}; request URL omitted") from None
        except (URLError, TimeoutError, ValueError):
            raise TelegramError("Telegram document delivery failed") from None
        if not result.get("ok"):
            raise TelegramError("Telegram rejected document delivery")


def webapp_url():
    value = settings.TELEGRAM_WEBAPP_URL
    try:
        url = urlsplit(value)
        allowed = url.scheme == "https" or (settings.TELEGRAM_TEST_MODE and url.scheme == "http")
        return value if allowed and url.hostname and not url.username and not url.password and not url.fragment else ""
    except ValueError:
        return ""


def catalog_message(client, chat_id):
    products = Product.objects.filter(active=True).order_by("price")
    unit = "демо-Stars" if settings.TELEGRAM_DEMO_MODE else "Stars"
    keyboard = [[{"text": f"{p.title} · {p.price} {unit}", "callback_data": "buy:" + p.sku}] for p in products]
    keyboard.append([{"text": "Мои покупки", "callback_data": "orders"}])
    if webapp_url():
        keyboard.insert(0, [{"text": "Открыть магазин", "web_app": {"url": webapp_url()}}])
    notice = (
        "Демо-магазин DogNellaf. Оплата имитируется, Stars не списываются. "
        if settings.TELEGRAM_DEMO_MODE
        else "Магазин цифровых материалов DogNellaf. "
    )
    client.call(
        "sendMessage",
        chat_id=chat_id,
        text=notice
        + "Попробуйте мини-курс «Фото товара на телефон»: посмотрите программу, подтвердите демо-покупку и откройте видеоурок в магазине. /terms — условия, /paysupport — помощь.",
        reply_markup={"inline_keyboard": keyboard},
    )


def send_access(client, workspace, order):
    grant = order.grant
    until = grant.ends_at.strftime("%d.%m.%Y %H:%M UTC") if grant.ends_at else "без ограничения срока"
    notice = "Демо-покупка завершена. Stars не списывались." if workspace.is_demo else "Оплата подтверждена."
    access_button = {"text": "Скачать материалы", "callback_data": "download:" + str(order.id)}
    if order.product_id == "photo-course" and webapp_url():
        access_button = {
            "text": "Смотреть уроки",
            "web_app": {"url": webapp_url() + ("&" if "?" in webapp_url() else "?") + "order=" + str(order.id)},
        }
    client.call(
        "sendMessage",
        chat_id=workspace.telegram_id,
        text=f"{notice} Заказ {str(order.id)[:8].upper()}. Доступ: {until}.",
        reply_markup={
            "inline_keyboard": [
                [access_button],
                [{"text": "Мои покупки", "callback_data": "orders"}],
            ]
        },
    )


def handle_update(client, update):
    query = update.get("pre_checkout_query")
    if query:
        if settings.TELEGRAM_DEMO_MODE:
            client.call(
                "answerPreCheckoutQuery",
                pre_checkout_query_id=query["id"],
                ok=False,
                error_message="Магазин работает в демо-режиме без списания Stars. Откройте /start.",
            )
            return
        try:
            workspace = Workspace.objects.get(telegram_id=query["from"]["id"], telegram_mode="stars", is_demo=False)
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
    payment = message.get("successful_payment")
    # A verified late receipt still belongs to the Stars workspace after a mode switch.
    mode = "demo" if settings.TELEGRAM_DEMO_MODE and not payment else "stars"
    workspace, _ = Workspace.objects.get_or_create(
        telegram_id=user_id, telegram_mode=mode, defaults={"is_demo": mode == "demo"}
    )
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
            if settings.TELEGRAM_DEMO_MODE:
                client.call(
                    "sendMessage",
                    chat_id=user_id,
                    text=(
                        f"{order.title}\n{order.product.description}\n\n"
                        f"Демо-цена {order.amount} Stars. Оплата имитируется, Stars не списываются. "
                        "Подтвердите демо-покупку, чтобы получить материалы."
                    ),
                    reply_markup={
                        "inline_keyboard": [
                            [{"text": "Демо-покупка без списания", "callback_data": "demo-pay:" + str(order.id)}],
                            [{"text": "Отменить", "callback_data": "demo-cancel:" + str(order.id)}],
                        ]
                    },
                )
                return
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
        if data.startswith(("demo-pay:", "demo-cancel:")):
            if not settings.TELEGRAM_DEMO_MODE:
                client.call("sendMessage", chat_id=user_id, text="Демо-кнопка больше неактивна. Откройте /start.")
                return
            action, order_id = data.split(":", 1)
            if action == "demo-pay":
                order, _ = services.simulate_payment(workspace, uuid.UUID(order_id))
                send_access(client, workspace, order)
            else:
                services.close_order(workspace, uuid.UUID(order_id), "cancelled")
                client.call("sendMessage", chat_id=user_id, text="Демо-покупка отменена. Stars не списывались.")
                catalog_message(client, user_id)
            return
        if data.startswith("download:"):
            order_id = uuid.UUID(data[9:])
            # Keep purchased files reachable after a payment-mode switch.
            order_workspace = Workspace.objects.filter(telegram_id=user_id, order__id=order_id).first()
            if not order_workspace:
                raise services.ShopError("Заказ не найден.", 404)
            order, data = services.content(order_workspace, order_id)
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
                text=("Демо-покупки. Stars не списывались.\n\n" if settings.TELEGRAM_DEMO_MODE else "")
                + ("\n".join(rows) or "У вас пока нет покупок."),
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
            text=(
                "Демо-магазин DogNellaf. Оплата имитируется, Stars не списываются. Материалы выдаются после нажатия «Демо-покупка без списания». "
                if settings.TELEGRAM_DEMO_MODE
                else "Демонстрационные цифровые материалы. Выдача после подтверждения оплаты Telegram. "
            )
            + "Разовые наборы доступны без срока; библиотека — 30 дней с ручным продлением. По вопросам оплаты: /paysupport.",
        )
    else:
        catalog_message(client, user_id)
