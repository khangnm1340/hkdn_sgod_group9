from django.urls import path

from .views import (
    AuthRulesView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
)

urlpatterns = [
    path("login", LoginView.as_view(), name="auth_login"),
    path("logout", LogoutView.as_view(), name="auth_logout"),
    path("register", RegisterView.as_view(), name="auth_register"),
    path("password/change", PasswordChangeView.as_view(), name="auth_password_change"),
    path("password/reset", PasswordResetRequestView.as_view(), name="auth_password_reset"),
    path("password/reset/confirm", PasswordResetConfirmView.as_view(), name="auth_password_reset_confirm"),
    path("rules", AuthRulesView.as_view(), name="auth_rules"),
]
