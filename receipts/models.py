from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q


class Status(models.TextChoices):
    PENDING = "pending", "На проверке"
    ACCEPTED = "accepted", "Принят"
    REJECTED = "rejected", "Отклонён"


MIN_AMOUNT = Decimal("1000.00")


class Receipt(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                              related_name="receipts", verbose_name="Участник")
    fn = models.CharField("ФН", max_length=16, validators=[
        RegexValidator(r"\A[0-9]{16}\Z", "Введите 16 цифр ФН.")])
    fd = models.CharField("ФД", max_length=10, validators=[
        RegexValidator(r"\A[0-9]{1,10}\Z", "Введите от 1 до 10 цифр ФД.")])
    fp = models.CharField("ФП", max_length=10, validators=[
        RegexValidator(r"\A[0-9]{1,10}\Z", "Введите от 1 до 10 цифр ФП.")])
    purchased_at = models.DateTimeField("Дата и время покупки")
    amount = models.DecimalField("Сумма покупки", max_digits=12, decimal_places=2,
                                 validators=[MinValueValidator(MIN_AMOUNT)])
    status = models.CharField("Статус", choices=Status, default=Status.PENDING, max_length=8)
    rejection_reason = models.TextField("Причина отказа", blank=True, default="")
    created_at = models.DateTimeField("Дата регистрации", auto_now_add=True)
    photo = models.BinaryField("Фото", null=True, editable=False)

    class Meta:
        verbose_name = "чек"
        verbose_name_plural = "чеки"
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["owner", "-created_at", "-id"], name="receipt_owner_recent")]
        constraints = [
            models.UniqueConstraint(fields=["fn", "fd", "fp"], name="receipt_fiscal_identity"),
            models.CheckConstraint(condition=Q(amount__gte=MIN_AMOUNT), name="receipt_min_amount"),
            models.CheckConstraint(condition=(
                (Q(status=Status.REJECTED) & ~Q(rejection_reason="")) |
                Q(status__in=[Status.PENDING, Status.ACCEPTED], rejection_reason="")
            ), name="receipt_decision_reason"),
        ]

    def clean(self):
        self.rejection_reason = self.rejection_reason.strip()
        if self.status == Status.REJECTED and not self.rejection_reason:
            raise ValidationError({"rejection_reason": "Укажите причину отказа для участника."})
        if self.status != Status.REJECTED:
            self.rejection_reason = ""

    def __str__(self):
        return f"Чек №{self.pk} · ФД {self.fd}"

