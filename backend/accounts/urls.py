from django.urls import path

from .views import (
    AuthRulesView,
    ChangePasswordView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
    UserMeView,
)

urlpatterns = [
    path("login", LoginView.as_view(), name="auth_login"),
    path("logout", LogoutView.as_view(), name="auth_logout"),
    path("register", RegisterView.as_view(), name="auth_register"),
    path("password/change", PasswordChangeView.as_view(), name="auth_password_change"),
    path("password/reset", PasswordResetRequestView.as_view(), name="auth_password_reset"),
    path("password/reset/confirm", PasswordResetConfirmView.as_view(), name="auth_password_reset_confirm"),
    path("rules", AuthRulesView.as_view(), name="auth_rules"),
    path("me", UserMeView.as_view(), name="user_me"),
    path("change-password", ChangePasswordView.as_view(), name="change_password"),
]
