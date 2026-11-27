"""Run explicitly with python manage.py test browser_checks (requires Playwright)."""
import os
from pathlib import Path
from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from receipts.models import Receipt, Status
from receipts.tests.test_receipts import PROMO, photo


@PROMO
@override_settings(ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"])
class PromotionBrowserTest(StaticLiveServerTestCase):
    def test_participant_and_moderator_journey(self):
        output = Path("output/playwright")
        output.mkdir(parents=True, exist_ok=True)
        password = "Example-for-test-only-381"
        get_user_model().objects.create_user("moderator", password=password, is_staff=True)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL") or None)
            mobile = browser.new_context(viewport={"width": 375, "height": 812}, locale="ru-RU")
            page = mobile.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(self.live_server_url)
            page.get_by_role("link", name="Создать аккаунт").click()
            page.locator("#id_username").fill("participant")
            page.locator("#id_password1").fill(password)
            page.locator("#id_password2").fill(password)
            page.get_by_role("button", name="Создать аккаунт").click()
            expect(page.get_by_role("heading", name="Регистрация чека")).to_be_visible()
            page.get_by_role("link", name="Личный кабинет", exact=True).click()
            expect(page.get_by_text("Здесь будет история ваших чеков")).to_be_visible()
            self.assert_no_overflow(page)
            page.screenshot(path=output / "mobile-empty.png", full_page=True)
            page.locator(".empty .primary").click()
            page.screenshot(path=output / "mobile-form.png", full_page=True)
            self.assert_no_overflow(page)
            page.get_by_role("button", name="Зарегистрировать чек").click()
            expect(page.locator("#error-fn")).to_have_text("Заполните это поле.")
            page.screenshot(path=output / "mobile-errors.png", full_page=True)
            page.locator("#qr-box summary").click()
            page.locator("#qr-line").fill("t=20260230T1215&s=1550.40&fn=0123456789012345&i=101&fp=999")
            page.locator("#qr-apply").click()
            expect(page.locator("#qr-result")).to_contain_text("Проверьте строку")
            page.locator("#qr-line").fill("t=20260315T121530&s=1550.40&fn=0123456789012345&i=101&fp=999")
            page.locator("#qr-apply").click()
            expect(page.locator("#id_purchased_at")).to_have_value("2026-03-15T12:15")
            expect(page.locator("#id_amount")).to_have_value("1550.40")
            page.locator(".upload summary").click()
            page.locator("#id_photo_upload").set_input_files({
                "name": "receipt.png", "mimeType": "image/png", "buffer": photo().read()
            })
            page.get_by_role("button", name="Зарегистрировать чек").click()
            expect(page.get_by_role("dialog")).to_be_visible()
            page.screenshot(path=output / "mobile-success.png", full_page=True)
            self.assert_no_overflow(page)
            page.get_by_role("dialog").get_by_role("link").click()
            expect(page.locator(".pill")).to_have_text("На проверке")
            expect(page.locator(".thumb img")).to_be_visible()
            self.assert_no_overflow(page)
            page.screenshot(path=output / "mobile-history.png", full_page=True)
            page.set_viewport_size({"width": 1600, "height": 900})
            admin = browser.new_context().new_page()
            admin.goto(self.live_server_url + "/admin/")
            admin.locator("#id_username").fill("moderator")
            admin.locator("#id_password").fill(password)
            admin.locator("input[type=submit]").click()
            admin.goto(self.live_server_url + "/admin/receipts/receipt/")
            admin.locator("#result_list tbody th a").first.click()
            admin.locator("#id_status").select_option("rejected")
            admin.locator("#id_rejection_reason").fill("На фото не читается номер документа.")
            admin.locator('input[name="_save"]').click()
            page.evaluate("window.__receiptPageMarker = true")
            expect(page.locator(".pill")).to_have_text("Отклонён", timeout=22000)
            expect(page.locator(".reason")).to_have_text("На фото не читается номер документа.")
            self.assertTrue(page.evaluate("window.__receiptPageMarker === true"))
            page.get_by_role("link", name="Регистрация чека", exact=True).click()
            page.screenshot(path=output / "desktop-form.png", full_page=True)
            self.assertEqual(errors, [])
            browser.close()

    def test_populated_history_and_pagination(self):
        output = Path("output/playwright")
        output.mkdir(parents=True, exist_ok=True)
        password = "Example-for-test-only-381"
        owner = get_user_model().objects.create_user("participant", password=password)
        for index in range(11):
            status = (Status.PENDING, Status.ACCEPTED, Status.REJECTED)[index % 3]
            Receipt.objects.create(
                owner=owner, fn="0123456789012345", fd=str(200 + index), fp="6980",
                purchased_at=timezone.make_aware(datetime(2026, 3, index + 1, 12, 15)),
                amount=Decimal("1499.90") + index * 25, status=status,
                rejection_reason="На фото не читается сумма." if status == Status.REJECTED else "",
            )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL") or None)
            page = browser.new_page(viewport={"width": 1600, "height": 900}, locale="ru-RU")
            page.goto(self.live_server_url + "/cabinet/")
            page.locator("#id_username").fill("participant")
            page.locator("#id_password").fill(password)
            page.get_by_role("button", name="Войти").click()
            expect(page.locator("tbody tr")).to_have_count(10)
            page.screenshot(path=output / "desktop-history.png", full_page=True)
            page.get_by_role("link", name="Далее →").click()
            expect(page.locator("tbody tr")).to_have_count(1)
            expect(page.locator(".receipt-cell")).to_contain_text("№")
            browser.close()

    def assert_no_overflow(self, page):
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),
                             page.evaluate("window.innerWidth"))
