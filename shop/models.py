import uuid
from datetime import timedelta

from django.db import models
from django.db.models import Q
from django.utils import timezone


class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    telegram_id = models.BigIntegerField(null=True)
    telegram_mode = models.CharField(max_length=5, choices=[("stars", "Stars"), ("demo", "Demo")], default="stars")
    is_demo = models.BooleanField(default=True)
    offset_seconds = models.PositiveIntegerField(default=0)
    generation = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["telegram_id", "telegram_mode"], name="telegram_buyer_mode")]

    def now(self):
        return timezone.now() + timedelta(seconds=self.offset_seconds)


class Product(models.Model):
    class Category(models.TextChoices):
        COURSES = "courses", "Видеокурсы"
        DOCUMENTS = "documents", "Документы"
        PROJECTS = "projects", "Проекты"
        CHECKLISTS = "checklists", "Чек-листы"
        LIBRARY = "library", "Библиотека"

    sku = models.SlugField(primary_key=True)
    category = models.CharField(max_length=20, choices=Category, default=Category.DOCUMENTS)
    title = models.CharField(max_length=100)
    description = models.TextField()
    price = models.PositiveIntegerField()
    days = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(price__gt=0), name="product_positive_price")]

    def __str__(self):
        return self.title


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает оплаты"
        PAID = "paid", "Оплачен"
        CANCELLED = "cancelled", "Отменён"
        FAILED = "failed", "Оплата не прошла"
        EXPIRED = "expired", "Счёт истёк"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    title = models.CharField(max_length=100)
    amount = models.PositiveIntegerField()
    days = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status, default=Status.PENDING)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="order_positive_amount")]


class Receipt(models.Model):
    charge_id = models.CharField(max_length=200, unique=True)
    order = models.ForeignKey(Order, on_delete=models.CASCADE)
    amount = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, default="XTR")
    needs_review = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class Grant(models.Model):
    order = models.OneToOneField(Order, primary_key=True, on_delete=models.CASCADE)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True)


class Event(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=30)
    text = models.CharField(max_length=250)
    at = models.DateTimeField()


class BotCursor(models.Model):
    name = models.CharField(primary_key=True, max_length=30)
    value = models.BigIntegerField(default=0)
