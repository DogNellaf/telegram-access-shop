import io
import json
import zipfile
from datetime import timedelta
from unittest.mock import Mock

from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from shop import services
from shop.catalog import LEGACY_CATALOG
from shop.courses import LESSONS
from shop.models import Product, Workspace
from shop.telegram import send_access
from shop.tests.test_miniapp import TOKEN, signed


class CourseTests(TestCase):
    def setUp(self):
        call_command("seed_catalog", stdout=io.StringIO())
        self.client.get("/")
        self.generation = self.client.get("/api/state").json()["state"]["generation"]

    def post(self, path, data):
        return self.client.post(
            path, json.dumps({"generation": self.generation, **data}), content_type="application/json"
        )

    def buy(self):
        response = self.post("/api/orders", {"sku": "photo-course"})
        self.assertEqual(response.status_code, 201)
        return response.json()["order_id"]

    def test_paid_course_video_captions_and_ranges_are_owner_protected(self):
        order_id = self.buy()
        url = f"/api/orders/{order_id}/lessons/1"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(url + "/captions").status_code, 403)
        self.assertEqual(self.post(f"/api/orders/{order_id}/action", {"action": "success"}).status_code, 200)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "video/mp4")
        self.assertEqual(response.content[4:8], b"ftyp")
        partial = self.client.get(url, HTTP_RANGE="bytes=0-31")
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.content, response.content[:32])
        self.assertEqual(self.client.get(url, HTTP_RANGE="bytes=999999999-").status_code, 416)
        self.assertContains(self.client.get(url + "/captions"), "WEBVTT")
        self.assertEqual(Client().get(url).status_code, 404)
        self.assertEqual(self.client.get(f"/api/orders/{order_id}/lessons/4").status_code, 404)
        workspace = Workspace.objects.get(pk=self.client.session["workspace"])
        grant = workspace.order_set.get(pk=order_id).grant
        grant.ends_at = workspace.now() - timedelta(seconds=1)
        grant.save(update_fields=["ends_at"])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_cancelled_course_has_no_access_and_archive_contains_real_lessons(self):
        order_id = self.buy()
        self.post(f"/api/orders/{order_id}/action", {"action": "cancelled"})
        self.assertEqual(self.client.get(f"/api/orders/{order_id}/lessons/1").status_code, 403)
        order_id = self.buy()
        self.post(f"/api/orders/{order_id}/action", {"action": "success"})
        response = self.client.get(f"/api/orders/{order_id}/download")
        data = b"".join(response.streaming_content)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(len(archive.namelist()), 3)
            self.assertTrue(all(archive.read(item["file"].name)[4:8] == b"ftyp" for item in LESSONS))

    @override_settings(TELEGRAM_WEBAPP_URL="https://shop.example/miniapp/")
    def test_chat_purchase_opens_the_bought_course_in_miniapp(self):
        workspace = Workspace.objects.create(telegram_id=222, is_demo=True)
        order = services.create_order(workspace, "photo-course")
        services.simulate_payment(workspace, order.id)
        client = Mock()
        send_access(client, workspace, order)
        button = client.call.call_args.kwargs["reply_markup"]["inline_keyboard"][0][0]
        self.assertEqual(button["text"], "Смотреть уроки")
        self.assertEqual(button["web_app"]["url"], "https://shop.example/miniapp/?order=" + str(order.id))

    def test_default_catalog_retires_old_fixtures_without_losing_paid_materials(self):
        brief = Product.objects.create(**LEGACY_CATALOG[0])
        workspace = Workspace.objects.create(telegram_id=222, is_demo=True)
        order = services.create_order(workspace, brief.pk)
        services.simulate_payment(workspace, order.id)
        Product.objects.create(
            sku="custom", category="documents", title="Материалы автора", description="Мой товар", price=125
        )
        call_command("seed_catalog", stdout=io.StringIO())
        self.assertFalse(Product.objects.get(pk="brief").active)
        self.assertTrue(Product.objects.get(pk="custom").active)
        self.assertEqual(Product.objects.get(pk="brief").price, 49)
        _, content = services.content(workspace, order.id)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(content)))


@override_settings(TELEGRAM_TOKEN=TOKEN, TELEGRAM_DEMO_MODE=True)
class TelegramCourseTests(TestCase):
    def test_telegram_identity_is_required_for_each_lesson(self):
        call_command("seed_catalog", stdout=io.StringIO())
        headers = {"HTTP_X_TELEGRAM_INIT_DATA": signed(101)}
        response = self.client.post(
            "/miniapp/api/orders", json.dumps({"sku": "photo-course"}), content_type="application/json", **headers
        )
        order_id = response.json()["order_id"]
        url = f"/miniapp/api/orders/{order_id}/lessons/1"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, **headers).status_code, 403)
        self.client.post(f"/miniapp/api/orders/{order_id}/checkout", "{}", content_type="application/json", **headers)
        self.assertEqual(self.client.get(url, **headers).status_code, 200)
        self.assertContains(self.client.get(url + "/captions", **headers), "WEBVTT")
        self.assertEqual(self.client.get(url, HTTP_X_TELEGRAM_INIT_DATA=signed(202)).status_code, 404)
