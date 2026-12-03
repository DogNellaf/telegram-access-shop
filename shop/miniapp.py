import json
from functools import wraps

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from . import services
from .course_media import lesson_response
from .models import Workspace
from .telegram import BotClient, TelegramError
from .telegram_auth import validate_init_data


def api(method):
    def decorate(fn):
        @wraps(fn)
        @csrf_exempt
        def wrapped(request, *args, **kwargs):
            if request.method != method:
                return JsonResponse({"error": "Метод недоступен."}, status=405)
            try:
                user_id = validate_init_data(request.headers.get("X-Telegram-Init-Data", ""))
                mode = "demo" if settings.TELEGRAM_DEMO_MODE else "stars"
                workspace, _ = Workspace.objects.get_or_create(
                    telegram_id=user_id, telegram_mode=mode, defaults={"is_demo": mode == "demo"}
                )
                if method == "POST":
                    request.data = json.loads(request.body or b"{}")
                    if not isinstance(request.data, dict):
                        raise services.ShopError("Некорректные данные запроса.", 400)
                return fn(request, workspace, *args, **kwargs)
            except services.ShopError as exc:
                return JsonResponse({"error": str(exc)}, status=exc.status)
            except (json.JSONDecodeError, UnicodeError, ValueError):
                return JsonResponse({"error": "Некорректные данные запроса."}, status=400)
            except TelegramError:
                return JsonResponse({"error": "Telegram временно недоступен. Повторите действие."}, status=502)

        return wrapped

    return decorate


@require_GET
def index(request):
    return render(
        request,
        "shop/miniapp.html",
        {
            "base": settings.BASE_PATH + "miniapp/",
            "bot_username": settings.TELEGRAM_BOT_USERNAME,
        },
    )


@api("GET")
def state(request, workspace):
    return JsonResponse({"state": services.snapshot(workspace)})


@api("POST")
def create_order(request, workspace):
    sku = request.data.get("sku")
    if not isinstance(sku, str):
        raise services.ShopError("Выберите товар.", 400)
    order = services.create_order(workspace, sku)
    return JsonResponse({"order_id": str(order.id), "state": services.snapshot(workspace)}, status=201)


@api("POST")
def checkout(request, workspace, order_id):
    order = services.find_order(workspace, order_id)
    if settings.TELEGRAM_DEMO_MODE:
        services.simulate_payment(workspace, order_id)
        return JsonResponse(
            {
                "message": "Демо-покупка завершена. Stars не списывались.",
                "state": services.snapshot(workspace),
            }
        )
    services.precheckout(workspace, order_id, order.amount, telegram_id=workspace.telegram_id)
    client = BotClient(settings.TELEGRAM_TOKEN, settings.TELEGRAM_TEST_MODE)
    invoice = client.call(
        "createInvoiceLink",
        title=order.title[:32],
        description=order.product.description[:255],
        payload="shop:" + str(order.id),
        currency="XTR",
        provider_token="",
        prices=[{"label": order.title, "amount": order.amount}],
    )
    return JsonResponse({"invoice_url": invoice})


@api("POST")
def cancel(request, workspace, order_id):
    services.close_order(workspace, order_id, "cancelled")
    return JsonResponse({"message": "Заказ отменён.", "state": services.snapshot(workspace)})


@api("POST")
def deliver(request, workspace, order_id):
    order, content = services.content(workspace, order_id)
    client = BotClient(settings.TELEGRAM_TOKEN, settings.TELEGRAM_TEST_MODE)
    client.document(workspace.telegram_id, order.product_id + "-templates.zip", content)
    return JsonResponse({"message": "ZIP отправлен в чат с ботом. Его можно скачать в Telegram."})


@api("GET")
def lesson(request, workspace, order_id, lesson_index, captions=False):
    return lesson_response(request, workspace, order_id, lesson_index, captions)
