import io
import re
from datetime import datetime

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Receipt

PHOTO_LIMIT = 5 * 1024 * 1024
DUPLICATE = "Такой чек уже зарегистрирован. Проверьте ФН, ФД и ФП."


class ReceiptAmountField(forms.DecimalField):
    def to_python(self, value):
        if value:
            value = str(value).strip().replace(",", ".")
            if not re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,2})?", value):
                raise ValidationError("Введите сумму цифрами, не более двух знаков после запятой.")
        return super().to_python(value)


class ReceiptForm(forms.ModelForm):
    amount = ReceiptAmountField(label="Сумма покупки", min_value=1000, max_digits=12, decimal_places=2,
                                error_messages={"min_value": "Минимальная сумма покупки — 1 000 ₽."})
    purchased_at = forms.CharField(label="Дата и время покупки", max_length=16)
    photo_upload = forms.FileField(label="Фото чека", required=False)

    class Meta:
        model = Receipt
        fields = ["fn", "fd", "fp", "purchased_at", "amount"]
        error_messages = {"amount": {"min_value": "Минимальная сумма покупки — 1 000 ₽."}}

    def clean_fd(self):
        return self.cleaned_data["fd"].lstrip("0") or "0"

    def clean_fp(self):
        return self.cleaned_data["fp"].lstrip("0") or "0"

    def clean_purchased_at(self):
        raw = self.cleaned_data["purchased_at"]
        try:
            local = datetime.strptime(raw, "%Y-%m-%dT%H:%M")
            if local.isoformat(timespec="minutes") != raw:
                raise ValueError
        except ValueError:
            raise ValidationError("Введите дату и время покупки.", code="invalid") from None
        if not settings.PROMO_START <= local.date() <= settings.PROMO_END:
            raise ValidationError("Дата покупки должна входить в период акции.", code="period")
        return forms.DateTimeField().clean(local)

    def clean_photo_upload(self):
        upload = self.cleaned_data.get("photo_upload")
        if not upload:
            return None
        if upload.size > PHOTO_LIMIT:
            raise ValidationError("Фото должно весить не более 5 МБ.")
        try:
            with Image.open(upload) as source:
                if source.format not in {"JPEG", "PNG"} or source.width * source.height > 20_000_000:
                    raise ValidationError("Загрузите JPEG или PNG до 20 мегапикселей.")
                source.load()
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((2000, 2000))
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=85)
                return buffer.getvalue()
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError, ValueError):
            raise ValidationError("Не удалось прочитать изображение JPEG или PNG.") from None

    def clean(self):
        data = super().clean()
        keys = ("fn", "fd", "fp")
        if all(key in data for key in keys):
            if Receipt.objects.filter(**{key: data[key] for key in keys}).exists():
                raise ValidationError(DUPLICATE, code="duplicate")
        return data

