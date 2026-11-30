from django.urls import path

from .views import (
    ChangePasswordView,
    LoginView,
    LogoutView,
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
    path("me/", UserMeView.as_view(), name="user_me"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
]
