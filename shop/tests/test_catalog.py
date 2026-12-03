import io
import zipfile
from datetime import timedelta

from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from shop import services
from shop.models import Product, Workspace


class CatalogTests(TestCase):
    def setUp(self):
        call_command("seed_catalog", include_legacy=True, stdout=io.StringIO())
        self.workspace = Workspace.objects.create()

    def test_categories_match_available_products(self):
        state = services.snapshot(self.workspace)
        self.assertEqual(len(state["products"]), 10)
        self.assertEqual(
            {c["slug"]: c["count"] for c in state["categories"]},
            {
                "courses": 3,
                "documents": 2,
                "projects": 2,
                "checklists": 2,
                "library": 1,
            },
        )
        Product.objects.filter(category="checklists").update(active=False)
        state = services.snapshot(self.workspace)
        self.assertEqual(len(state["products"]), 8)
        self.assertNotIn("checklists", [c["slug"] for c in state["categories"]])

    def test_new_products_deliver_actual_advertised_files(self):
        expected = {
            "proposal": {"01-proposal.md", "02-stages.md", "03-email.md"},
            "budget": {"estimate.csv", "expenses.csv", "payments.csv"},
            "launch": {"launch.md"},
            "quality": {"01-interface.md", "02-errors.md", "03-handover.md"},
        }
        for sku, names in expected.items():
            with self.subTest(sku=sku):
                order = services.create_order(self.workspace, sku)
                services.simulate_payment(self.workspace, order.id)
                _, content = services.content(self.workspace, order.id)
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    self.assertEqual(set(archive.namelist()), names)
                    self.assertIsNone(archive.testzip())
                    self.assertTrue(all(archive.read(name).decode("utf-8").strip() for name in names))
        library = services.create_order(self.workspace, "library")
        services.simulate_payment(self.workspace, library.id)
        _, content = services.content(self.workspace, library.id)
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            self.assertTrue(set.union(*expected.values()).issubset(archive.namelist()))
            self.assertIn("01-discovery.md", archive.namelist())
            self.assertIn("tasks.csv", archive.namelist())

    def test_seed_preserves_merchant_category_and_price(self):
        Product.objects.filter(pk="brief").update(category="checklists", price=123)
        call_command("seed_catalog", stdout=io.StringIO())
        product = Product.objects.get(pk="brief")
        self.assertEqual(product.category, "checklists")
        self.assertEqual(product.price, 123)


class CatalogMigrationTests(TransactionTestCase):
    def test_existing_paid_order_and_merchant_data_survive_categories(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old_target = [("shop", "0002_telegram_demo_workspaces")]
        try:
            executor.migrate(old_target)
            old = executor.loader.project_state(old_target).apps
            product = old.get_model("shop", "Product").objects.create(
                sku="project",
                title="Свой проект",
                description="Мои материалы",
                price=99,
            )
            workspace = old.get_model("shop", "Workspace").objects.create(telegram_id=101, is_demo=False)
            now = timezone.now()
            order = old.get_model("shop", "Order").objects.create(
                workspace=workspace,
                product=product,
                title="Прежний набор",
                amount=79,
                status="paid",
                created_at=now,
                expires_at=now + timedelta(minutes=15),
                paid_at=now,
            )
            old.get_model("shop", "Grant").objects.create(order=order, starts_at=now)
            old.get_model("shop", "Receipt").objects.create(order=order, charge_id="legacy-paid", amount=79)
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            from shop.models import Grant, Order, Receipt

            call_command("seed_catalog", stdout=io.StringIO())
            migrated = Product.objects.get(pk="project")
            self.assertEqual(migrated.category, "projects")
            self.assertEqual(migrated.price, 99)
            self.assertEqual(migrated.title, "Свой проект")
            self.assertEqual(Order.objects.get(pk=order.pk).amount, 79)
            self.assertTrue(Grant.objects.filter(order_id=order.pk).exists())
            self.assertEqual(Receipt.objects.get(charge_id="legacy-paid").amount, 79)
        finally:
            MigrationExecutor(connection).migrate(latest)
