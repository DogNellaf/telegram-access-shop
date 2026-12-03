import hashlib
import hmac
import io
import json
import time
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import urlencode

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings

from shop import services
from shop.models import Grant, Order, Receipt, Workspace
from shop.telegram import BotClient, TelegramError, handle_update

TOKEN = "123:miniapp-test-token"


def signed(user_id=101, issued=None, user=None, extra=None):
    values = {
        "auth_date": str(int(time.time()) if issued is None else issued),
        "query_id": "miniapp-query",
        "user": json.dumps({"id": user_id, "first_name": "Данил"} if user is None else user, ensure_ascii=False),
        **(extra or {}),
    }
    secret = hmac.digest(b"WebAppData", TOKEN.encode(), "sha256")
    check = "\n".join(key + "=" + value for key, value in sorted(values.items()))
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


@override_settings(TELEGRAM_TOKEN=TOKEN, TELEGRAM_DEMO_MODE=True)
class MiniAppTests(TestCase):
    def setUp(self):
        call_command("seed_catalog", include_legacy=True, stdout=io.StringIO())
        self.client = Client(enforce_csrf_checks=True)

    def request(self, path="state", data=None, auth=None):
        headers = {"HTTP_X_TELEGRAM_INIT_DATA": signed() if auth is None else auth}
        url = "/miniapp/api/" + path
        return (
            self.client.get(url, **headers)
            if data is None
            else self.client.post(url, json.dumps(data), content_type="application/json", **headers)
        )

    def buy(self, sku="brief"):
        response = self.request("orders", {"sku": sku})
        self.assertEqual(response.status_code, 201)
        return response.json()["order_id"]

    def test_missing_forged_and_expired_identity_rejected_without_workspace(self):
        for raw in (
            "",
            signed().replace("101", "102"),
            signed(issued=int(time.time()) - 3601),
            signed(issued=int(time.time()) + 60),
        ):
            with self.subTest(raw_length=len(raw)):
                self.assertEqual(self.request(auth=raw).status_code, 401)
        self.assertFalse(Workspace.objects.exists())

    def test_duplicate_fields_and_invalid_user_ids_rejected(self):
        for raw in (
            signed() + "&auth_date=1",
            signed(user={"id": True}),
            signed(user={"id": "101"}),
            signed(user={"id": -1}),
            signed(user=[]),
        ):
            self.assertEqual(self.request(auth=raw).status_code, 401)

    def test_valid_signed_unicode_and_optional_signature_accepted(self):
        response = self.request(auth=signed(extra={"signature": "telegram-ed25519-signature"}))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["state"]["demo"])
        workspace = Workspace.objects.get(telegram_id=101)
        self.assertEqual(workspace.telegram_mode, "demo")

    @override_settings(TELEGRAM_TOKEN="")
    def test_unconfigured_miniapp_fails_closed(self):
        self.assertEqual(self.request().status_code, 401)

    def test_demo_checkout_replay_and_chat_history_share_access(self):
        order_id = self.buy("library")
        self.assertFalse(Grant.objects.exists())
        for _ in range(2):
            response = self.request(f"orders/{order_id}/checkout", {})
            self.assertEqual(response.status_code, 200)
        self.assertEqual(Grant.objects.count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)
        self.assertIn("Stars не списывались", response.json()["message"])
        bot = Mock()
        handle_update(
            bot,
            {
                "callback_query": {
                    "id": "cb",
                    "from": {"id": 101},
                    "data": "orders",
                    "message": {"chat": {"type": "private"}},
                }
            },
        )
        self.assertIn(str(order_id)[:8].upper(), bot.call.call_args.kwargs["text"])

    def test_chat_purchase_is_visible_in_miniapp(self):
        bot = Mock()
        handle_update(
            bot,
            {
                "callback_query": {
                    "id": "cb",
                    "from": {"id": 101},
                    "data": "buy:brief",
                    "message": {"chat": {"type": "private"}},
                }
            },
        )
        order = Order.objects.get()
        services.simulate_payment(order.workspace, order.id)
        state = self.request().json()["state"]
        self.assertEqual(state["orders"][0]["id"], str(order.id))
        self.assertTrue(state["orders"][0]["access"])

    def test_foreign_orders_cannot_be_checked_out_cancelled_or_delivered(self):
        order_id = self.buy()
        for action in ("checkout", "cancel", "deliver"):
            self.assertEqual(self.request(f"orders/{order_id}/{action}", {}, auth=signed(102)).status_code, 404)
        self.assertFalse(Grant.objects.exists())

    def test_cancelled_and_expired_orders_do_not_grant_access(self):
        order_id = self.buy()
        self.assertEqual(self.request(f"orders/{order_id}/cancel", {}).status_code, 200)
        self.assertEqual(self.request(f"orders/{order_id}/checkout", {}).status_code, 409)
        expired = self.buy()
        Workspace.objects.update(offset_seconds=960)
        self.assertEqual(self.request(f"orders/{expired}/checkout", {}).status_code, 409)
        self.assertFalse(Grant.objects.exists())

    @patch("shop.miniapp.BotClient")
    def test_zip_delivered_only_to_verified_buyer(self, client):
        order_id = self.buy()
        self.assertEqual(self.request(f"orders/{order_id}/deliver", {}).status_code, 403)
        client.return_value.document.assert_not_called()
        self.request(f"orders/{order_id}/checkout", {})
        response = self.request(f"orders/{order_id}/deliver", {})
        self.assertEqual(response.status_code, 200)
        args = client.return_value.document.call_args.args
        self.assertEqual(args[0], 101)
        self.assertEqual(args[1], "brief-templates.zip")
        self.assertTrue(args[2].startswith(b"PK"))
        Workspace.objects.update(offset_seconds=31 * 86400)
        # A permanent pack remains downloadable after a month.
        self.assertEqual(self.request(f"orders/{order_id}/deliver", {}).status_code, 200)

    @patch("shop.miniapp.BotClient")
    def test_expired_library_cannot_be_delivered(self, client):
        order_id = self.buy("library")
        self.request(f"orders/{order_id}/checkout", {})
        Workspace.objects.update(offset_seconds=31 * 86400)
        self.assertEqual(self.request(f"orders/{order_id}/deliver", {}).status_code, 403)
        client.return_value.document.assert_not_called()

    @patch("shop.miniapp.BotClient")
    def test_delivery_failure_keeps_access_for_retry(self, client):
        order_id = self.buy()
        self.request(f"orders/{order_id}/checkout", {})
        client.return_value.document.side_effect = TelegramError("unavailable")
        self.assertEqual(self.request(f"orders/{order_id}/deliver", {}).status_code, 502)
        self.assertEqual(Grant.objects.count(), 1)

    @override_settings(TELEGRAM_DEMO_MODE=False)
    @patch("shop.miniapp.BotClient")
    def test_native_checkout_uses_invoice_link_and_waits_for_receipt(self, client):
        client.return_value.call.return_value = "https://t.me/$invoice"
        order_id = self.buy()
        response = self.request(f"orders/{order_id}/checkout", {"action": "success"})
        self.assertEqual(response.json()["invoice_url"], "https://t.me/$invoice")
        args = client.return_value.call.call_args
        self.assertEqual(args.args[0], "createInvoiceLink")
        self.assertEqual(args.kwargs["currency"], "XTR")
        self.assertEqual(args.kwargs["payload"], "shop:" + order_id)
        self.assertFalse(Grant.objects.exists())

    def test_browser_session_cannot_access_telegram_history(self):
        order_id = self.buy()
        self.client.get("/")
        browser = self.client.get("/api/state").json()["state"]
        self.assertEqual(browser["orders"], [])
        self.assertEqual(self.client.get(f"/api/orders/{order_id}/download").status_code, 404)

    def test_miniapp_frame_policy_is_limited_to_telegram(self):
        response = self.client.get("/miniapp/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("X-Frame-Options", response)
        self.assertIn("frame-ancestors 'self' https://web.telegram.org", response["Content-Security-Policy"])
        self.assertIn("https://telegram.org", response["Content-Security-Policy"])
        self.assertEqual(response["Cache-Control"], "no-store")
        standalone = self.client.get("/")
        self.assertEqual(standalone["X-Frame-Options"], "SAMEORIGIN")

    def test_api_does_not_accept_wrong_method_or_array(self):
        self.assertEqual(self.request("orders").status_code, 405)
        self.assertEqual(self.request("orders", []).status_code, 400)


@override_settings(TELEGRAM_TOKEN=TOKEN, TELEGRAM_WEBAPP_URL="https://shop.example/miniapp/", TELEGRAM_TEST_MODE=False)
class ConfigureBotTests(TestCase):
    @patch("shop.telegram.urlopen")
    def test_api_and_upload_identify_the_client_to_the_relay(self, opener):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"ok":true,"result":{}}'
        opener.return_value = response
        client = BotClient(TOKEN, False)
        client.call("getMe")
        client.document(101, "test.zip", b"PK")
        for call in opener.call_args_list:
            self.assertTrue(call.args[0].get_header("User-agent").startswith("telegram-access-shop"))

    @override_settings(TELEGRAM_PROXY="http://proxy.example:3128", TELEGRAM_API_URL="https://relay.example")
    @patch("shop.telegram.build_opener")
    def test_api_and_document_delivery_use_configured_proxy(self, opener):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"ok":true,"result":{}}'
        opener.return_value.open.return_value = response
        client = BotClient(TOKEN, False)
        self.assertTrue(client.base.startswith("https://relay.example/bot"))
        client.call("getMe")
        client.document(101, "test.zip", b"PK")
        self.assertEqual(opener.return_value.open.call_count, 2)

    @patch("shop.management.commands.configurebot.BotClient")
    def test_configures_real_webapp_menu(self, client):
        client.return_value.call.side_effect = [{"username": "shop_bot"}, True]
        call_command("configurebot", stdout=io.StringIO())
        self.assertEqual(client.return_value.call.call_args.args[0], "setChatMenuButton")
        self.assertEqual(
            client.return_value.call.call_args.kwargs["menu_button"]["web_app"]["url"], "https://shop.example/miniapp/"
        )

    @override_settings(TELEGRAM_WEBAPP_URL="http://shop.example/miniapp/")
    def test_public_menu_requires_https(self):
        with self.assertRaises(CommandError):
            call_command("configurebot")

    def test_http_error_diagnostics_do_not_leak_token(self):
        client = BotClient(TOKEN, False)
        error = HTTPError(client.base + "getUpdates", 409, "conflict", {}, None)
        with patch("shop.telegram.urlopen", side_effect=error), self.assertRaises(TelegramError) as caught:
            client.call("getUpdates")
        self.assertIn("HTTP 409", str(caught.exception))
        self.assertNotIn(TOKEN, str(caught.exception))
