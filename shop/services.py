import io
import zipfile
from collections import Counter
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .catalog import FILES
from .courses import COURSES, describe
from .models import Event, Grant, Order, Product, Receipt, Workspace


class ShopError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def event(order, kind, text, now):
    Event.objects.create(order=order, kind=kind, text=text, at=now)


def expire(workspace):
    # Called under the workspace lock before changing demo orders.
    for order in Order.objects.filter(workspace=workspace, status="pending", expires_at__lte=workspace.now()):
        order.status = "expired"
        order.save(update_fields=["status"])
        event(order, "expired", "Срок счёта истёк. Доступ не выдан.", workspace.now())


def locked(workspace):
    return Workspace.objects.select_for_update().get(pk=workspace.pk)


@transaction.atomic
def create_order(workspace, sku):
    workspace = locked(workspace)
    expire(workspace)
    if workspace.is_demo and workspace.order_set.count() >= 50:
        raise ShopError("В демосессии уже 50 заказов. Начните заново.", 429)
    try:
        product = Product.objects.get(pk=sku, active=True)
    except Product.DoesNotExist as exc:
        raise ShopError("Товар недоступен.", 404) from exc
    now = workspace.now()
    order = Order.objects.create(
        workspace=workspace,
        product=product,
        title=product.title,
        amount=product.price,
        days=product.days,
        created_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    event(order, "created", "Счёт создан. Ожидаем подтверждение платежа.", now)
    return order


def check_invoice(order, amount, currency, telegram_id=None):
    if currency != "XTR" or type(amount) is not int or amount != order.amount:
        raise ShopError("Сумма или валюта не совпадает со счётом.")
    if telegram_id is not None and order.workspace.telegram_id != telegram_id:
        raise ShopError("Этот счёт создан для другого покупателя.", 403)


@transaction.atomic
def precheckout(workspace, order_id, amount, currency="XTR", telegram_id=None):
    workspace = locked(workspace)
    expire(workspace)
    order = find_order(workspace, order_id)
    check_invoice(order, amount, currency, telegram_id)
    if order.status != "pending":
        raise ShopError("Счёт уже закрыт. Создайте новый.")
    return order


def find_order(workspace, order_id):
    try:
        return Order.objects.select_related("workspace", "product").get(pk=order_id, workspace=workspace)
    except (Order.DoesNotExist, ValueError, ValidationError) as exc:
        raise ShopError("Заказ не найден.", 404) from exc


@transaction.atomic
def settle(workspace, order_id, charge_id, amount, currency="XTR", telegram_id=None):
    workspace = locked(workspace)
    order = find_order(workspace, order_id)
    check_invoice(order, amount, currency, telegram_id)
    if not isinstance(charge_id, str) or not 1 <= len(charge_id) <= 200:
        raise ShopError("Некорректный идентификатор платежа.", 400)
    receipt = Receipt.objects.filter(charge_id=charge_id).first()
    if receipt:
        if receipt.order_id != order.id or receipt.amount != amount or receipt.currency != currency:
            raise ShopError("Этот платёж уже связан с другим заказом.")
        return order, False
    try:
        with transaction.atomic():
            receipt = Receipt.objects.create(charge_id=charge_id, order=order, amount=amount, currency=currency)
    except IntegrityError as exc:
        raise ShopError("Этот платёж уже обработан.") from exc
    if order.status == "paid":
        receipt.needs_review = True
        receipt.save(update_fields=["needs_review"])
        event(order, "review", "Получен другой платёж за оплаченный заказ. Нужна проверка продавца.", workspace.now())
        return order, False
    # A verified Telegram successful_payment is proof of money received, even if a
    # local timer or cancellation raced with it. New pre-checkouts remain blocked.
    now = workspace.now()
    end = None
    if order.days:
        previous = (
            Grant.objects.filter(order__workspace=workspace, order__product_id=order.product_id, ends_at__gt=now)
            .order_by("-ends_at")
            .first()
        )
        end = max(now, previous.ends_at if previous else now) + timedelta(days=order.days)
    Grant.objects.create(order=order, starts_at=now, ends_at=end)
    order.status, order.paid_at = "paid", now
    order.save(update_fields=["status", "paid_at"])
    event(
        order,
        "paid",
        "Демо-покупка завершена без списания Stars."
        if workspace.is_demo
        else "Платёж подтверждён. Материалы доступны покупателю.",
        now,
    )
    return order, True


@transaction.atomic
def simulate_payment(workspace, order_id):
    workspace = locked(workspace)
    if not workspace.is_demo:
        raise ShopError("Имитация доступна только для демо-покупок.", 403)
    order = find_order(workspace, order_id)
    charge_id = "demo:" + str(order.id)
    if order.status != "paid":
        precheckout(workspace, order.id, order.amount)
    elif not Receipt.objects.filter(order=order, charge_id=charge_id).exists():
        raise ShopError("Заказ не относится к этой демо-покупке.")
    return settle(workspace, order.id, charge_id, order.amount)


@transaction.atomic
def close_order(workspace, order_id, status):
    workspace = locked(workspace)
    expire(workspace)
    order = find_order(workspace, order_id)
    if status not in ("cancelled", "failed") or order.status != "pending":
        raise ShopError("Можно закрыть только счёт, ожидающий оплаты.")
    order.status = status
    order.save(update_fields=["status"])
    event(
        order,
        status,
        "Покупатель отменил оплату." if status == "cancelled" else "Тестовая оплата не прошла. Доступ не выдан.",
        workspace.now(),
    )
    return order


def paid_order(workspace, order_id):
    order = find_order(workspace, order_id)
    grant = Grant.objects.filter(order=order).first()
    if order.status != "paid" or not grant or (grant.ends_at and grant.ends_at <= workspace.now()):
        raise ShopError("Доступ неактивен. Для библиотеки оформите новый срок.", 403)
    return order


def content(workspace, order_id):
    order = paid_order(workspace, order_id)
    if course := COURSES.get(order.product_id):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
            for lesson in course["lessons"]:
                archive.write(lesson["file"], lesson["file"].name)
        return order, data.getvalue()
    files = (
        FILES[order.product_id]
        if order.product_id != "library"
        else {k: v for group in FILES.values() for k, v in group.items()}
    )
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            archive.writestr(name, text.encode("utf-8"))
    return order, data.getvalue()


@transaction.atomic
def snapshot(workspace):
    workspace = locked(workspace)
    expire(workspace)
    orders = list(Order.objects.filter(workspace=workspace).select_related("product").prefetch_related("events"))
    grants = {g.order_id: g for g in Grant.objects.filter(order__workspace=workspace)}

    def serialize(order):
        grant = grants.get(order.id)
        active = bool(grant and (grant.ends_at is None or grant.ends_at > workspace.now()))
        return {
            "id": str(order.id),
            "number": str(order.id)[:8].upper(),
            "sku": order.product_id,
            "title": order.title,
            "amount": order.amount,
            "status": order.status,
            "status_label": order.get_status_display(),
            "created_at": order.created_at.isoformat(),
            "expires_at": order.expires_at.isoformat(),
            "access": active,
            "access_until": grant.ends_at.isoformat() if grant and grant.ends_at else None,
            "events": [{"kind": e.kind, "text": e.text, "at": e.at.isoformat()} for e in order.events.order_by("id")],
            "course": describe(order.product_id),
        }

    products = list(
        Product.objects.filter(active=True)
        .order_by("price")
        .values("sku", "title", "description", "price", "days", "category")
    )
    counts = Counter(product["category"] for product in products)
    for product in products:
        product["course"] = describe(product["sku"])
    return {
        "now": workspace.now().isoformat(),
        "demo": workspace.is_demo,
        "generation": workspace.generation,
        "products": products,
        "categories": [
            {"slug": slug, "title": title, "count": counts[slug]}
            for slug, title in Product.Category.choices
            if counts[slug]
        ],
        "orders": [serialize(order) for order in orders],
        "stats": {
            "orders": len(orders),
            "paid": sum(o.status == "paid" for o in orders),
            "stars": sum(o.amount for o in orders if o.status == "paid"),
            "grants": sum(1 for g in grants.values() if not g.ends_at or g.ends_at > workspace.now()),
        },
    }
