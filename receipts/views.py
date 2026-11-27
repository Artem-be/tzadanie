from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.paginator import Paginator
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .forms import DUPLICATE, ReceiptForm
from .models import Receipt


def promotion(request):
    return {"promo_start": settings.PROMO_START, "promo_end": settings.PROMO_END,
            "promo_zone": settings.TIME_ZONE}


@require_GET
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


@require_http_methods(["GET", "POST"])
def signup(request):
    if request.user.is_authenticated:
        return redirect("register_receipt")
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("register_receipt")
    return render(request, "receipts/signup.html", {"form": form})


@never_cache
@require_http_methods(["GET", "POST"])
def register_receipt(request):
    ajax = request.headers.get("Accept") == "application/json"
    if not request.user.is_authenticated:
        if ajax:
            return JsonResponse({"message": "Войдите в аккаунт и повторите отправку."}, status=401)
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.path)
    form = ReceiptForm(request.POST if request.method == "POST" else None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            receipt = form.save(commit=False)
            receipt.owner = request.user
            receipt.photo = form.cleaned_data["photo_upload"]
            try:
                with transaction.atomic():
                    receipt.save()
            except IntegrityError:
                if not Receipt.objects.filter(fn=receipt.fn, fd=receipt.fd, fp=receipt.fp).exists():
                    raise
                form.add_error(None, DUPLICATE)
            else:
                message = f"Чек №{receipt.pk} зарегистрирован и отправлен на проверку."
                if ajax:
                    return JsonResponse({"id": receipt.pk, "message": message}, status=201)
                messages.success(request, message)
                return redirect("cabinet")
        if ajax:
            return JsonResponse({"errors": form.errors.get_json_data()}, status=422)
    return render(request, "receipts/register.html", {"form": form})


def personal_page(request):
    receipts = Receipt.objects.filter(owner=request.user).defer("photo").annotate(has_photo=Q(photo__isnull=False))
    return Paginator(receipts, 10).get_page(request.GET.get("page", 1))


@never_cache
@login_required
@require_GET
def cabinet(request):
    return render(request, "receipts/cabinet.html", {"page": personal_page(request)})


@never_cache
@require_GET
def api_receipts(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Требуется вход."}, status=401)
    page = personal_page(request)
    return JsonResponse({
        "count": page.paginator.count, "page": page.number, "pages": page.paginator.num_pages,
        "results": [{
            "id": r.pk, "purchased_at": timezone.localtime(r.purchased_at).isoformat(),
            "created_at": timezone.localtime(r.created_at).isoformat(), "amount": str(r.amount),
            "status": r.status, "status_label": r.get_status_display(), "rejection_reason": r.rejection_reason,
            "fn": r.fn, "fd": r.fd, "fp": r.fp,
        } for r in page],
    })


@never_cache
@login_required
@require_GET
def receipt_photo(request, pk):
    rows = Receipt.objects.all() if request.user.is_staff else Receipt.objects.filter(owner=request.user)
    receipt = get_object_or_404(rows.only("photo"), pk=pk, photo__isnull=False)
    return HttpResponse(bytes(receipt.photo), content_type="image/jpeg")

