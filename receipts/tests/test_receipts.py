import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image

from receipts.forms import ReceiptForm
from receipts.models import Receipt, Status

User = get_user_model()
PROMO = override_settings(PROMO_START=date(2026, 3, 1), PROMO_END=date(2026, 3, 31),
                          TIME_ZONE="Europe/Moscow")
DATA = {"fn": "0123456789012345", "fd": "123", "fp": "900",
        "purchased_at": "2026-03-15T15:40", "amount": "1000.00"}
JSON = {"HTTP_ACCEPT": "application/json"}


def photo():
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "#335544").save(buffer, format="PNG")
    return SimpleUploadedFile("receipt.png", buffer.getvalue(), content_type="image/png")


@PROMO
class ReceiptTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("participant")
        cls.other = User.objects.create_user("other")
        cls.staff = User.objects.create_user("moderator", is_staff=True)

    def setUp(self):
        self.client.force_login(self.owner)

    def submit(self, **changes):
        return self.client.post("/", {**DATA, **changes}, **JSON)

    def test_valid_register_ignores_client_owner_and_status(self):
        result = self.submit(owner=self.other.pk, status="accepted", rejection_reason="чужой текст")
        self.assertEqual(result.status_code, 201)
        row = Receipt.objects.get()
        self.assertEqual((row.owner, row.status, row.rejection_reason), (self.owner, Status.PENDING, ""))
        self.assertEqual(timezone.localtime(row.purchased_at).hour, 15)

    def test_campaign_boundaries_are_inclusive_in_local_time(self):
        for raw in ("2026-03-01T00:00", "2026-03-31T23:59"):
            with self.subTest(raw=raw):
                form = ReceiptForm({**DATA, "purchased_at": raw})
                self.assertTrue(form.is_valid(), form.errors)
        for raw in ("2026-02-28T23:59", "2026-04-01T00:00", "2026-02-31T12:00", "2026-03-11"):
            with self.subTest(raw=raw):
                self.assertIn("purchased_at", self.submit(purchased_at=raw).json()["errors"])

    def test_amount_formats_and_minimum(self):
        for value in ("1000", "1000,00", "1001.01"):
            with self.subTest(value=value):
                self.assertTrue(ReceiptForm({**DATA, "amount": value}).is_valid())
        for value in ("", "999.99", "-1000", "1000.001", "1e3", "10000000000", "NaN"):
            with self.subTest(value=value):
                self.assertIn("amount", self.submit(amount=value).json()["errors"])

    def test_fiscal_fields_require_ascii_digits_and_correct_lengths(self):
        for key, value in (("fn", "12"), ("fn", "a" * 16), ("fn", "１" * 16),
                           ("fd", ""), ("fp", "12345678901"), ("fd", "1b2"), ("fp", "1.2")):
            with self.subTest(key=key, value=value):
                self.assertIn(key, self.submit(**{key: value}).json()["errors"])

    def test_duplicate_is_global_after_rejection_and_normalises_leading_zeroes(self):
        self.submit(fd="000123")
        Receipt.objects.update(status=Status.REJECTED, rejection_reason="Не виден QR-код")
        self.client.force_login(self.other)
        response = self.submit(fp="0900")
        self.assertEqual(response.status_code, 422)
        self.assertIn("уже зарегистрирован", response.json()["errors"]["__all__"][0]["message"])
        self.assertEqual(Receipt.objects.count(), 1)

    def test_no_javascript_registration_redirects_to_cabinet(self):
        response = self.client.post("/", {**DATA, "amount": "1000,50"}, follow=True)
        self.assertContains(response, "отправлен на проверку")
        self.assertEqual(response.request["PATH_INFO"], "/cabinet/")

    def test_auth_required_and_api_is_read_only(self):
        self.assertEqual(self.client.post("/api/receipts/").status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get("/api/receipts/").status_code, 401)
        self.assertEqual(self.submit().status_code, 401)
        self.assertEqual(self.client.get("/cabinet/").status_code, 302)

    def test_cabinet_and_api_are_private_paginated_and_ordered(self):
        self.submit(fd="999", amount="777777.11")
        self.client.force_login(self.other)
        for i in range(11):
            self.assertEqual(self.submit(fd=str(i)).status_code, 201)
        query = f"?owner={self.owner.pk}&user_id={self.owner.pk}&all=1"
        first = self.client.get("/api/receipts/" + query).json()
        self.assertEqual((first["count"], first["pages"], len(first["results"])), (11, 2, 10))
        self.assertEqual([row["fd"] for row in first["results"]], [str(x) for x in range(10, 0, -1)])
        last = self.client.get("/api/receipts/?page=2").json()
        self.assertEqual([r["fd"] for r in last["results"]], ["0"])
        self.assertNotContains(self.client.get("/cabinet/" + query), "777777")
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/api/receipts/" + query).json()["count"], 0)

    def test_photos_are_decoded_and_private(self):
        self.submit(photo_upload=photo())
        url = f"/receipts/{Receipt.objects.get().pk}/photo/"
        response = self.client.get(url)
        self.assertEqual(Image.open(io.BytesIO(response.content)).format, "JPEG")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_bad_photos_rejected_before_saving(self):
        for file in (SimpleUploadedFile("fake.jpg", b"plain text", content_type="image/jpeg"),
                     SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1))):
            self.assertIn("photo_upload", self.submit(photo_upload=file).json()["errors"])
        self.assertFalse(Receipt.objects.exists())

    def test_staff_moderation_requires_reason_and_clears_old_reason(self):
        self.submit()
        row = Receipt.objects.get()
        url = f"/admin/receipts/receipt/{row.pk}/change/"
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 200)
        for status, reason, expected in [(Status.REJECTED, "   ", 200),
                                         (Status.REJECTED, "Дата не читается", 302),
                                         (Status.ACCEPTED, "Дата не читается", 302)]:
            with self.subTest(status=status, reason=reason):
                response = self.client.post(url, {"status": status, "rejection_reason": reason, "_save": "1"})
                self.assertEqual(response.status_code, expected)
                row.refresh_from_db()
                if expected == 200:
                    self.assertEqual(row.status, Status.PENDING)
                else:
                    self.assertEqual(row.rejection_reason, reason if status == Status.REJECTED else "")

    def test_csv_exports_only_selected_accepted_receipts(self):
        for fd in ("1", "2", "3"):
            self.submit(fd=fd)
        Receipt.objects.filter(fd__in=["1", "3"]).update(status=Status.ACCEPTED)
        self.client.force_login(self.staff)
        selected = list(Receipt.objects.filter(fd__in=["1", "2"]).values_list("pk", flat=True))
        response = self.client.post("/admin/receipts/receipt/", {
            "action": "export_accepted", "_selected_action": selected, "index": "0"})
        data = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual([r[3] for r in data], ["ФД", "1"])


@PROMO
@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL transaction isolation")
class DuplicateRaceTests(TransactionTestCase):
    def test_concurrent_posts_have_one_winner(self):
        users = [User.objects.create_user(f"u{i}") for i in range(2)]
        clients = [Client(), Client()]
        for client, user in zip(clients, users):
            client.force_login(user)
        barrier = Barrier(2)
        save = Receipt.save

        def together(instance, *args, **kwargs):
            barrier.wait(timeout=10)
            return save(instance, *args, **kwargs)

        def post(client):
            try:
                return client.post("/", DATA, **JSON).status_code
            finally:
                close_old_connections()

        with patch.object(Receipt, "save", together), ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(post, clients)), [201, 422])
        self.assertEqual(Receipt.objects.count(), 1)
