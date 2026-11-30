from django.urls import path

from .views import (
    ChangePasswordView,
    LogoutView,
    RegisterView,
    UserMeView,
)

urlpatterns = [
    path("register/", RegisterView.as_view(), name="register"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", UserMeView.as_view(), name="user_me"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
]
