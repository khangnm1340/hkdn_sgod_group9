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
    path("login/", LoginView.as_view(), name="auth_login_slash"),
    path("logout", LogoutView.as_view(), name="auth_logout"),
    path("logout/", LogoutView.as_view(), name="auth_logout_slash"),
    path("register", RegisterView.as_view(), name="auth_register"),
    path("register/", RegisterView.as_view(), name="auth_register_slash"),
    path("password/change", PasswordChangeView.as_view(), name="auth_password_change"),
    path("password/change/", PasswordChangeView.as_view(), name="auth_password_change_slash"),
    path("password/reset", PasswordResetRequestView.as_view(), name="auth_password_reset"),
    path("password/reset/", PasswordResetRequestView.as_view(), name="auth_password_reset_slash"),
    path("password/reset/confirm", PasswordResetConfirmView.as_view(), name="auth_password_reset_confirm"),
    path("password/reset/confirm/", PasswordResetConfirmView.as_view(), name="auth_password_reset_confirm_slash"),
    path("rules", AuthRulesView.as_view(), name="auth_rules"),
    path("rules/", AuthRulesView.as_view(), name="auth_rules_slash"),
    path("me/", UserMeView.as_view(), name="user_me"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
]
