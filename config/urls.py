from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from receipts import views

urlpatterns = [
    path("", views.register_receipt, name="register_receipt"),
    path("cabinet/", views.cabinet, name="cabinet"),
    path("accounts/signup/", views.signup, name="signup"),
    path("accounts/login/", LoginView.as_view(template_name="receipts/login.html"), name="login"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("api/receipts/", views.api_receipts, name="api_receipts"),
    path("receipts/<int:pk>/photo/", views.receipt_photo, name="receipt_photo"),
    path("admin/", admin.site.urls),
    path("health/", views.health, name="health"),
]

