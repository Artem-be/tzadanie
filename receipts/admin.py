import csv

from django.contrib import admin
from django.db.models import BooleanField, Case, Value, When
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from .models import Receipt, Status


@admin.action(description="Скачать принятые из выбранных в CSV", permissions=["view"])
def export_accepted(modeladmin, request, queryset):
    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = 'attachment; filename="accepted-receipts.csv"'
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["ID", "Участник (ID)", "ФН", "ФД", "ФП", "Дата покупки", "Сумма"])
    for item in queryset.filter(status=Status.ACCEPTED).iterator():
        writer.writerow([item.pk, item.owner_id, item.fn, item.fd, item.fp,
                         timezone.localtime(item.purchased_at).isoformat(), item.amount])
    return response


@admin.register(Receipt)
class ReceiptAdmin(admin.ModelAdmin):
    list_display = ("id", "owner", "purchased_at", "amount", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("=fn", "=fd", "=fp", "owner__username")
    list_select_related = ("owner",)
    readonly_fields = ("owner", "fn", "fd", "fp", "purchased_at", "amount", "created_at", "attachment")
    fields = (*readonly_fields, "status", "rejection_reason")
    actions = (export_accepted,)

    def get_queryset(self, request):
        return super().get_queryset(request).defer("photo").annotate(has_photo=Case(
            When(photo__isnull=False, then=Value(True)), default=Value(False), output_field=BooleanField()
        ))

    @admin.display(description="Фото чека")
    def attachment(self, obj):
        if obj.has_photo:
            return format_html('<a href="{}">Открыть фотографию</a>', reverse("receipt_photo", args=[obj.pk]))
        return "Фото не приложено"

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_staff

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


admin.site.site_header = "Чек на удачу · Модерация"
admin.site.site_title = "Модерация чеков"

