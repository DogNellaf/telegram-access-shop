from django.core.management.base import BaseCommand

from shop.catalog import CATALOG, LEGACY_CATALOG
from shop.models import Product


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument(
            "--include-legacy",
            action="store_true",
            help="Include earlier technical sample products for compatibility tests.",
        )

    def handle(self, *args, **options):
        for item in CATALOG + (LEGACY_CATALOG if options["include_legacy"] else []):
            Product.objects.get_or_create(sku=item["sku"], defaults={k: v for k, v in item.items() if k != "sku"})
        for item in LEGACY_CATALOG:
            # Retire only untouched demo fixtures. Merchant edits and purchase history remain intact.
            Product.objects.filter(**item).update(active=options["include_legacy"])
        self.stdout.write("Catalog ready")
