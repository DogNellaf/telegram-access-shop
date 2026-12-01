from django.core.management.base import BaseCommand

from shop.catalog import CATALOG
from shop.models import Product


class Command(BaseCommand):
    def handle(self, *args, **options):
        for item in CATALOG:
            Product.objects.get_or_create(sku=item["sku"], defaults={k: v for k, v in item.items() if k != "sku"})
        self.stdout.write("Catalog ready")
