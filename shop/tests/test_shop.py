import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from shop import services
from shop.models import Event, Grant, Order, Product, Receipt, Workspace
from shop.telegram import BotClient, TelegramError, handle_update


def seed():
    call_command("seed_catalog", include_legacy=True, stdout=io.StringIO())


class ShopTests(TestCase):
    def setUp(self):
        seed()
        self.workspace = Workspace.objects.create()

    def order(self, sku="brief"):
        return services.create_order(self.workspace, sku)

    def pay(self, order, charge="charge-1"):
        return services.settle(self.workspace, order.id, charge, order.amount)

    def test_seed_does_not_overwrite_merchant_changes(self):
        Product.objects.filter(pk="brief").update(price=99)
        seed()
        self.assertEqual(Product.objects.get(pk="brief").price, 99)

    def test_purge_only_removes_old_anonymous_demo_workspaces(self):
        anonymous = Workspace.objects.create(is_demo=True)
        telegram = Workspace.objects.create(is_demo=True, telegram_id=102030)
        native = Workspace.objects.create(is_demo=False, telegram_id=102031)
        order = services.create_order(telegram, "brief")
        services.simulate_payment(telegram, order.id)
        Workspace.objects.filter(pk__in=[anonymous.pk, telegram.pk, native.pk]).update(
            created_at=timezone.now() - timedelta(days=3)
        )
        call_command("purge_demo", stdout=io.StringIO())
        self.assertFalse(Workspace.objects.filter(pk=anonymous.pk).exists())
        self.assertTrue(Workspace.objects.filter(pk=telegram.pk).exists())
        self.assertTrue(Workspace.objects.filter(pk=native.pk).exists())
        self.assertTrue(Order.objects.filter(pk=order.pk, status="paid").exists())
        self.assertTrue(Receipt.objects.filter(order_id=order.pk).exists())
        self.assertTrue(Grant.objects.filter(order_id=order.pk).exists())

    def test_order_snapshots_price_and_period(self):
        order = self.order("library")
        Product.objects.filter(pk="library").update(price=999, days=60)
        self.assertEqual(order.amount, 149)
        self.pay(order)
        self.assertAlmostEqual(
            (Grant.objects.get(order=order).ends_at - self.workspace.now()).total_seconds(), 30 * 86400, delta=3
        )

    def test_precheckout_does_not_deliver(self):
        order = self.order()
        services.precheckout(self.workspace, order.id, order.amount)
        self.assertFalse(Grant.objects.exists())

    def test_success_and_download_real_zip(self):
        order = self.order()
        self.pay(order)
        _, data = services.content(self.workspace, order.id)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(len(archive.namelist()), 3)
            self.assertIn("созвон", archive.read("01-discovery.md").decode())

    def test_pending_order_cannot_download(self):
        with self.assertRaises(services.ShopError):
            services.content(self.workspace, self.order().id)

    def test_duplicate_payment_does_not_deliver_twice(self):
        order = self.order("library")
        self.pay(order)
        end = Grant.objects.get(order=order).ends_at
        _, created = self.pay(order)
        self.assertFalse(created)
        self.assertEqual(Grant.objects.count(), 1)
        self.assertEqual(Grant.objects.get(order=order).ends_at, end)
        self.assertEqual(Event.objects.filter(kind="paid").count(), 1)

    def test_charge_cannot_be_reused_for_another_order(self):
        self.pay(self.order())
        with self.assertRaises(services.ShopError):
            self.pay(self.order("project"))
        self.assertEqual(Grant.objects.count(), 1)

    def test_second_charge_is_recorded_for_review_without_second_grant(self):
        order = self.order()
        self.pay(order)
        self.pay(order, "charge-2")
        self.assertEqual(Grant.objects.count(), 1)
        self.assertTrue(Receipt.objects.get(charge_id="charge-2").needs_review)

    def test_wrong_amount_currency_and_boolean_are_rejected(self):
        order = self.order()
        for amount, currency in [(1, "XTR"), (order.amount, "RUB"), (True, "XTR")]:
            with self.subTest(amount=amount, currency=currency), self.assertRaises(services.ShopError):
                services.settle(self.workspace, order.id, "invalid", amount, currency)
        self.assertFalse(Receipt.objects.exists())

    def test_cancelled_and_failed_orders_do_not_grant_access(self):
        for status in ("cancelled", "failed"):
            order = self.order()
            services.close_order(self.workspace, order.id, status)
            with self.assertRaises(services.ShopError):
                services.precheckout(self.workspace, order.id, order.amount)
        self.assertFalse(Grant.objects.exists())

    def test_invoice_expiry_is_recorded_once(self):
        order = self.order()
        self.workspace.offset_seconds = 960
        self.workspace.save()
        services.snapshot(self.workspace)
        services.snapshot(self.workspace)
        order.refresh_from_db()
        self.assertEqual(order.status, "expired")
        self.assertEqual(Event.objects.filter(kind="expired").count(), 1)
        with self.assertRaises(services.ShopError):
            services.precheckout(self.workspace, order.id, order.amount)

    def test_verified_success_after_local_expiry_still_delivers(self):
        order = self.order()
        self.workspace.offset_seconds = 960
        self.workspace.save()
        services.snapshot(self.workspace)
        self.pay(order)
        self.assertEqual(Grant.objects.count(), 1)

    def test_subscription_expires_but_permanent_pack_remains(self):
        pack, subscription = self.order(), self.order("library")
        self.pay(pack, "pack")
        self.pay(subscription, "library")
        self.workspace.offset_seconds = 31 * 86400
        self.workspace.save()
        with self.assertRaises(services.ShopError):
            services.content(self.workspace, subscription.id)
        self.assertTrue(services.content(self.workspace, pack.id)[1])

    def test_renewal_extends_existing_subscription(self):
        first = self.order("library")
        self.pay(first)
        end = Grant.objects.get(order=first).ends_at
        second = self.order("library")
        self.pay(second, "renewal")
        self.assertEqual(Grant.objects.get(order=second).ends_at, end + timedelta(days=30))

    def test_cross_workspace_access_is_rejected(self):
        order = self.order()
        other = Workspace.objects.create()
        for fn in (services.content, services.find_order):
            with self.assertRaises(services.ShopError):
                fn(other, order.id)

    def test_inactive_and_unknown_products_rejected(self):
        Product.objects.filter(pk="brief").update(active=False)
        for sku in ("brief", "unknown"):
            with self.assertRaises(services.ShopError):
                self.order(sku)

    def test_invalid_identifiers_are_domain_errors(self):
        with self.assertRaises(services.ShopError):
            services.find_order(self.workspace, "not-a-uuid")


class ApiTests(TestCase):
    def setUp(self):
        seed()
        self.client.get("/")
        self.state = self.client.get("/api/state").json()["state"]

    def post(self, path, data=None, client=None):
        return (client or self.client).post(
            path, json.dumps({"generation": self.state["generation"], **(data or {})}), content_type="application/json"
        )

    def test_full_purchase_http_and_protected_download(self):
        result = self.post("/api/orders", {"sku": "brief"})
        self.assertEqual(result.status_code, 201)
        order_id = result.json()["order_id"]
        url = f"/api/orders/{order_id}/download"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.post(f"/api/orders/{order_id}/action", {"action": "success"}).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(Client().get(url).status_code, 404)

    def test_api_simulation_hidden_in_bot_only_mode(self):
        with override_settings(DEMO_MODE=False):
            self.assertEqual(self.client.get("/api/state").status_code, 404)
            self.assertEqual(self.post("/api/orders", {"sku": "brief"}).status_code, 404)

    def test_guided_page_uses_same_session_and_respects_demo_mode(self):
        workspace_id = self.client.session["workspace"]
        response = self.client.get("/?guided=1&embedded=1")
        self.assertTemplateUsed(response, "shop/guided.html")
        self.assertContains(response, "Открыть доступ к курсу")
        self.assertEqual(self.client.session["workspace"], workspace_id)
        with override_settings(DEMO_MODE=False):
            self.assertEqual(self.client.get("/?guided=1").status_code, 404)

    def test_reset_increments_generation_and_rejects_stale_creates(self):
        self.post("/api/orders", {"sku": "brief"})
        reset = self.post("/api/reset")
        self.assertEqual(reset.json()["state"]["generation"], 1)
        self.assertEqual(self.post("/api/orders", {"sku": "brief"}).status_code, 409)
        self.assertFalse(Order.objects.exists())

    def test_csrf_required_for_mutation(self):
        secure = Client(enforce_csrf_checks=True)
        secure.get("/")
        self.assertEqual(self.post("/api/orders", {"sku": "brief"}, secure).status_code, 403)

    def test_api_rejects_arrays_and_unknown_actions(self):
        self.assertEqual(self.client.post("/api/orders", "[]", content_type="application/json").status_code, 400)
        self.assertEqual(self.post("/api/advance", {"days": True}).status_code, 400)


class FakeBot:
    def __init__(self):
        self.calls = []

    def call(self, method, **kwargs):
        self.calls.append((method, kwargs))
        return {}

    def document(self, *args):
        self.calls.append(("document", args))


@override_settings(TELEGRAM_DEMO_MODE=False)
class BotTests(TestCase):
    def setUp(self):
        seed()
        self.bot = FakeBot()
        self.workspace = Workspace.objects.create(telegram_id=101, is_demo=False)
        self.order = services.create_order(self.workspace, "brief")

    def test_invoice_currency_payload_and_single_price(self):
        handle_update(
            self.bot,
            {
                "callback_query": {
                    "id": "cb",
                    "from": {"id": 101},
                    "data": "buy:library",
                    "message": {"chat": {"type": "private", "id": 101}},
                }
            },
        )
        method, params = self.bot.calls[-1]
        self.assertEqual(method, "sendInvoice")
        self.assertEqual(params["currency"], "XTR")
        self.assertEqual(params["provider_token"], "")
        self.assertEqual(len(params["prices"]), 1)

    def test_precheckout_checks_buyer(self):
        handle_update(
            self.bot,
            {
                "pre_checkout_query": {
                    "id": "pc",
                    "from": {"id": 102},
                    "invoice_payload": "shop:" + str(self.order.id),
                    "currency": "XTR",
                    "total_amount": 49,
                }
            },
        )
        self.assertFalse(self.bot.calls[-1][1]["ok"])

    def test_successful_payment_and_replay_grant_once(self):
        update = {
            "message": {
                "from": {"id": 101},
                "chat": {"type": "private", "id": 101},
                "successful_payment": {
                    "invoice_payload": "shop:" + str(self.order.id),
                    "currency": "XTR",
                    "total_amount": 49,
                    "telegram_payment_charge_id": "tg-1",
                },
            }
        }
        handle_update(self.bot, update)
        handle_update(self.bot, update)
        self.assertEqual(Grant.objects.count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)
        self.assertIn("Оплата подтверждена", self.bot.calls[-1][1]["text"])

    def test_bot_downloads_actual_zip(self):
        services.settle(self.workspace, self.order.id, "tg-file", 49, telegram_id=101)
        handle_update(
            self.bot,
            {
                "callback_query": {
                    "id": "cb",
                    "from": {"id": 101},
                    "data": "download:" + str(self.order.id),
                    "message": {"chat": {"type": "private", "id": 101}},
                }
            },
        )
        self.assertEqual(self.bot.calls[-1][0], "document")
        self.assertTrue(self.bot.calls[-1][1][2].startswith(b"PK"))

    def test_paysupport_is_available(self):
        handle_update(self.bot, {"message": {"from": {"id": 101}, "chat": {"type": "private"}, "text": "/paysupport"}})
        self.assertEqual(self.bot.calls[-1][0], "sendMessage")

    def test_native_mode_rejects_demo_checkout_button(self):
        handle_update(
            self.bot,
            {
                "callback_query": {
                    "id": "cb",
                    "from": {"id": 101},
                    "data": "demo-pay:" + str(self.order.id),
                    "message": {"chat": {"type": "private", "id": 101}},
                }
            },
        )
        self.assertFalse(Grant.objects.exists())
        self.assertIn("больше неактивна", self.bot.calls[-1][1]["text"])

    def test_adapter_test_url_and_token_safe_error(self):
        client = BotClient("secret-token", test=True)
        self.assertTrue(client.base.endswith("/test/"))
        with patch("shop.telegram.urlopen", side_effect=TimeoutError), self.assertRaises(TelegramError) as error:
            client.call("getMe")
        self.assertNotIn("secret-token", str(error.exception))


@override_settings(TELEGRAM_DEMO_MODE=True)
class DemoBotTests(TestCase):
    def setUp(self):
        seed()
        self.bot = FakeBot()

    def callback(self, data, user_id=101):
        handle_update(
            self.bot,
            {
                "callback_query": {
                    "id": "cb",
                    "from": {"id": user_id},
                    "data": data,
                    "message": {"chat": {"type": "private", "id": user_id}},
                }
            },
        )

    def buy(self, sku="brief"):
        self.callback("buy:" + sku)
        return Order.objects.latest("created_at")

    def test_catalog_and_confirmation_disclose_simulation_without_invoice(self):
        handle_update(self.bot, {"message": {"from": {"id": 101}, "chat": {"type": "private"}, "text": "/start"}})
        self.assertIn("Stars не списываются", self.bot.calls[-1][1]["text"])
        order = self.buy()
        self.assertTrue(order.workspace.is_demo)
        self.assertEqual(order.workspace.telegram_mode, "demo")
        self.assertIn("Stars не списываются", self.bot.calls[-1][1]["text"])
        self.assertFalse(any(method == "sendInvoice" for method, _ in self.bot.calls))
        self.assertFalse(Grant.objects.exists())
        with self.assertRaises(services.ShopError):
            services.content(order.workspace, order.id)

    def test_confirm_replay_and_download(self):
        order = self.buy("library")
        self.callback("demo-pay:" + str(order.id))
        end = Grant.objects.get(order=order).ends_at
        self.callback("demo-pay:" + str(order.id))
        self.assertEqual(Grant.objects.count(), 1)
        self.assertEqual(Grant.objects.get(order=order).ends_at, end)
        self.assertEqual(Receipt.objects.get().charge_id, "demo:" + str(order.id))
        self.assertIn("Stars не списывались", self.bot.calls[-1][1]["text"])
        self.assertIn("без списания", Event.objects.get(order=order, kind="paid").text)
        self.callback("orders")
        self.assertIn("Демо-покупки", self.bot.calls[-1][1]["text"])
        self.callback("download:" + str(order.id))
        self.assertEqual(self.bot.calls[-1][0], "document")
        self.assertTrue(self.bot.calls[-1][1][2].startswith(b"PK"))

    def test_manual_renewal_extends_access_once(self):
        first = self.buy("library")
        self.callback("demo-pay:" + str(first.id))
        end = Grant.objects.get(order=first).ends_at
        second = self.buy("library")
        self.callback("demo-pay:" + str(second.id))
        self.assertEqual(Grant.objects.get(order=second).ends_at, end + timedelta(days=30))

    def test_demo_cannot_confirm_another_buyers_order(self):
        order = self.buy()
        with self.assertRaises(services.ShopError):
            self.callback("demo-pay:" + str(order.id), user_id=102)
        self.assertFalse(Grant.objects.exists())
        self.callback("demo-pay:" + str(order.id))
        with self.assertRaises(services.ShopError):
            self.callback("download:" + str(order.id), user_id=102)

    def test_demo_checkout_cannot_settle_native_order(self):
        workspace = Workspace.objects.create(telegram_id=101, is_demo=False)
        native_order = services.create_order(workspace, "brief")
        with self.assertRaises(services.ShopError):
            self.callback("demo-pay:" + str(native_order.id))
        with self.assertRaises(services.ShopError):
            services.simulate_payment(workspace, native_order.id)
        self.assertFalse(Receipt.objects.exists())

    def test_cancelled_and_expired_demo_orders_cannot_be_confirmed(self):
        cancelled = self.buy()
        self.callback("demo-cancel:" + str(cancelled.id))
        with self.assertRaises(services.ShopError):
            self.callback("demo-pay:" + str(cancelled.id))
        expired = self.buy()
        Workspace.objects.filter(pk=expired.workspace_id).update(offset_seconds=960)
        with self.assertRaises(services.ShopError):
            self.callback("demo-pay:" + str(expired.id))
        self.assertFalse(Grant.objects.exists())

    def test_demo_disallows_native_precheckout(self):
        handle_update(self.bot, {"pre_checkout_query": {"id": "pc"}})
        self.assertEqual(self.bot.calls[-1][0], "answerPreCheckoutQuery")
        self.assertFalse(self.bot.calls[-1][1]["ok"])

    def test_demo_and_native_histories_are_separate_for_same_buyer(self):
        demo_order = self.buy()
        self.callback("demo-pay:" + str(demo_order.id))
        with override_settings(TELEGRAM_DEMO_MODE=False):
            self.callback("orders")
            self.assertIn("пока нет покупок", self.bot.calls[-1][1]["text"])
            self.callback("buy:brief")
            self.assertEqual(self.bot.calls[-1][0], "sendInvoice")
        self.assertEqual(Workspace.objects.filter(telegram_id=101).count(), 2)

    def test_late_native_payment_is_recorded_after_switching_to_demo(self):
        workspace = Workspace.objects.create(telegram_id=101, is_demo=False)
        native_order = services.create_order(workspace, "brief")
        handle_update(
            self.bot,
            {
                "message": {
                    "from": {"id": 101},
                    "chat": {"type": "private"},
                    "successful_payment": {
                        "invoice_payload": "shop:" + str(native_order.id),
                        "currency": "XTR",
                        "total_amount": 49,
                        "telegram_payment_charge_id": "tg-late",
                    },
                }
            },
        )
        self.assertEqual(Grant.objects.get().order_id, native_order.id)
        self.assertFalse(Grant.objects.get().order.workspace.is_demo)
        self.assertIn("Оплата подтверждена", self.bot.calls[-1][1]["text"])
        self.callback("download:" + str(native_order.id))
        self.assertEqual(self.bot.calls[-1][0], "document")
        self.assertTrue(self.bot.calls[-1][1][2].startswith(b"PK"))


class ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        seed()

    def test_concurrent_replays_create_one_grant(self):
        workspace = Workspace.objects.create()
        order = services.create_order(workspace, "library")

        def pay(_):
            close_old_connections()
            try:
                return services.settle(workspace, order.id, "same-charge", 149)[1]
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(pay, range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(Grant.objects.count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)
