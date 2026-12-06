from django.urls import path

from .views import (
    AdminUserDeleteView,
    AdminUserListView,
    AssignRoleView,
    AuthRulesView,
    EmailResendView,
    EmailVerifyView,
    LoginView,
    LogoutView,
    MockOPACheckView,
    PasswordChangeView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RegisterView,
)

urlpatterns = [
    path("login", LoginView.as_view(), name="auth_login"),
    path("logout", LogoutView.as_view(), name="auth_logout"),
    path("register", RegisterView.as_view(), name="auth_register"),
    path("email/verify", EmailVerifyView.as_view(), name="auth_email_verify"),
    path("email/resend", EmailResendView.as_view(), name="auth_email_resend"),
    path("password/change", PasswordChangeView.as_view(), name="auth_password_change"),
    path("password/reset", PasswordResetRequestView.as_view(), name="auth_password_reset"),
    path("password/reset/confirm", PasswordResetConfirmView.as_view(), name="auth_password_reset_confirm"),
    path("rules", AuthRulesView.as_view(), name="auth_rules"),
    path("mock-check", MockOPACheckView.as_view(), name="auth_mock_check"),
    path("assign-role", AssignRoleView.as_view(), name="auth_assign_role"),
    path("users", AdminUserListView.as_view(), name="auth_user_list"),
    path("users/<str:user_id>", AdminUserDeleteView.as_view(), name="auth_user_delete"),
]
