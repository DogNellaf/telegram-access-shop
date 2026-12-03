import json
from functools import wraps

from django.conf import settings
from django.db import transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET

from . import services
from .course_media import lesson_response
from .models import Workspace


def workspace_for(request):
    value = request.session.get("workspace")
    if value:
        workspace = Workspace.objects.filter(pk=value, is_demo=True, telegram_id__isnull=True).first()
        if workspace:
            return workspace
    workspace = Workspace.objects.create()
    request.session["workspace"] = str(workspace.id)
    return workspace


def api(method):
    def decorate(fn):
        @wraps(fn)
        def wrapped(request, *args, **kwargs):
            if not settings.DEMO_MODE:
                return JsonResponse({"error": "Браузерная симуляция выключена."}, status=404)
            if request.method != method:
                return JsonResponse({"error": "Метод недоступен."}, status=405)
            workspace = workspace_for(request)
            try:
                if method == "POST":
                    request.data = json.loads(request.body or b"{}")
                    if not isinstance(request.data, dict):
                        raise services.ShopError("Ожидается JSON-объект.", 400)
                if method == "POST":
                    with transaction.atomic():
                        workspace = services.locked(workspace)
                        if not request.path.endswith("/api/reset") and (
                            type(request.data.get("generation")) is not int
                            or request.data["generation"] != workspace.generation
                        ):
                            raise services.ShopError("Демосессия была сброшена. Повторите действие.")
                        return fn(request, workspace, *args, **kwargs)
                return fn(request, workspace, *args, **kwargs)
            except services.ShopError as exc:
                return JsonResponse({"error": str(exc), "state": services.snapshot(workspace)}, status=exc.status)
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
                return JsonResponse({"error": "Некорректные данные запроса."}, status=400)

        return wrapped

    return decorate


@ensure_csrf_cookie
@require_GET
def index(request):
    if not settings.DEMO_MODE:
        return HttpResponse("Браузерное демо выключено. Магазин доступен в Telegram.", status=404)
    workspace_for(request)
    return render(
        request,
        "shop/index.html" if request.GET.get("advanced") == "1" else "shop/guided.html",
        {"base": settings.BASE_PATH, "embedded": request.GET.get("embedded") == "1"},
    )


@require_GET
def health(request):
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok", "demo": settings.DEMO_MODE})


@api("GET")
def state(request, workspace):
    return JsonResponse({"state": services.snapshot(workspace)})


@api("POST")
def order_create(request, workspace):
    if not isinstance(request.data.get("sku"), str):
        raise services.ShopError("Выберите товар.", 400)
    order = services.create_order(workspace, request.data["sku"])
    return JsonResponse({"order_id": str(order.id), "state": services.snapshot(workspace)}, status=201)


@api("POST")
def order_action(request, workspace, order_id):
    action = request.data.get("action")
    if action == "success":
        order = services.find_order(workspace, order_id)
        if order.status == "paid":
            raise services.ShopError("Заказ уже оплачен. Для повтора используйте повтор события.")
        services.precheckout(workspace, order_id, order.amount)
        _, created = services.settle(workspace, order_id, "demo:" + str(order_id), order.amount)
        message = (
            "Оплата подтверждена. Материалы доступны в разделе «Мои покупки»." if created else "Событие уже обработано."
        )
    elif action == "repeat":
        order = services.find_order(workspace, order_id)
        if order.status != "paid":
            raise services.ShopError("Сначала завершите оплату.")
        services.settle(workspace, order_id, "demo:" + str(order_id), order.amount)
        message = "Повтор принят: заказ и доступ остались в одном экземпляре."
    elif action in ("cancelled", "failed"):
        services.close_order(workspace, order_id, action)
        message = (
            "Оплата отменена." if action == "cancelled" else "Тестовая оплата не прошла. Можно создать новый счёт."
        )
    else:
        raise services.ShopError("Неизвестное действие.", 400)
    return JsonResponse({"message": message, "state": services.snapshot(workspace)})


@api("POST")
@transaction.atomic
def advance(request, workspace):
    workspace = services.locked(workspace)
    days = request.data.get("days")
    minutes = request.data.get("minutes")
    if days == 31 and type(days) is int and minutes is None:
        seconds = 31 * 86400
    elif minutes == 16 and type(minutes) is int and days is None:
        seconds = 16 * 60
    else:
        raise services.ShopError("Выберите 16 минут или 31 день.", 400)
    if workspace.offset_seconds + seconds > 366 * 86400:
        raise services.ShopError("Достигнут предел времени демо. Начните заново.")
    workspace.offset_seconds += seconds
    workspace.save(update_fields=["offset_seconds"])
    return JsonResponse({"message": "Время демосессии изменено.", "state": services.snapshot(workspace)})


@api("POST")
@transaction.atomic
def reset(request, workspace):
    workspace = services.locked(workspace)
    workspace.order_set.all().delete()
    workspace.offset_seconds = 0
    workspace.generation += 1
    workspace.save(update_fields=["offset_seconds", "generation"])
    return JsonResponse({"message": "Новая демосессия готова.", "state": services.snapshot(workspace)})


@api("GET")
def lesson(request, workspace, order_id, lesson_index, captions=False):
    return lesson_response(request, workspace, order_id, lesson_index, captions)


@api("GET")
def download(request, workspace, order_id):
    import io

    order, data = services.content(workspace, order_id)
    return FileResponse(
        io.BytesIO(data),
        as_attachment=True,
        filename=order.product_id + "-templates.zip",
        content_type="application/zip",
    )
